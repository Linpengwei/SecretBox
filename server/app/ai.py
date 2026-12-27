from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import httpx
from pydantic import ValidationError

from .config import settings
from .hardening import assert_safe_upstream_url
from .models import ProviderConfig, VaultRecord
from .redaction import (
    AI_METADATA_FIELD_KEYS,
    PGPASS_LINE_RE,
    REDACTED,
    cli_user_password_spans,
    is_secret_key,
    pasted_cli_secret,
    redact_cli_secret_flags,
    redact_json_secret_values,
    redact_known_secrets,
    redact_pgpass,
    redact_uri_params,
    strip_uri_credentials,
    uri_spans,
)
from .schemas import VaultFieldPayload, fields_from_json
from .security import decrypt_password, decrypt_totp, scrub_totp_uris

logger = logging.getLogger("secretbox.ai")

# Resolve ties between already-matched services, e.g. "本地 Redis" when
# several entries contain Redis. Never recall a record or send extra data
# to a provider on the strength of an alias alone.
_ENVIRONMENT_HINTS = tuple(
    re.compile(rf"{label}|(?<![a-z0-9])(?:{aliases})(?![a-z0-9])")
    for label, aliases in (
        ("本地", r"local|localhost|loopback|127\.0\.0\.1"),
        ("开发", "dev|development"),
        ("测试", "test|testing|qa"),
        ("预发", "staging|preprod"),
        ("生产|线上", "prod|production"),
        ("内网", "internal|intranet"),
        ("只读", "readonly|read-only"),
    )
)


@dataclass(slots=True)
class EnrichedItem:
    item_type: str
    template_type: str | None
    name: str
    notes: str
    tags: list[str]
    fields: list[VaultFieldPayload]


@dataclass(slots=True)
class ParsedPastedSecret:
    item_type: str
    template_type: str | None
    primary_secret: str | None
    name: str | None
    notes: str | None
    tags: list[str]
    fields: list[VaultFieldPayload]
    redacted_excerpt: str | None


class AIService:
    # Deterministic priority order for secret/username lookup; sets alone would
    # make multi-secret pastes resolve differently per process (PYTHONHASHSEED).
    SECRET_KEY_ORDER = (
        "password", "passwd", "pwd", "secret", "secret_key", "secretkey",
        "secret-key", "sasl_password", "rabbitmq_password", "rediscli_auth",
        "aws_secret_access_key", "api_key", "apikey", "token", "sk",
        "secret_access_key", "client_secret", "pass", "passphrase", "license", "licence",
        "serial_number", "wifi", "private_key",
    )
    SECRET_KEYS = frozenset(SECRET_KEY_ORDER)
    USERNAME_KEYS = {"username", "user", "account", "login", "email", "sasl_username", "aws_access_key_id"}
    USERNAME_KEY_ORDER = ("username", "user", "account", "login", "email", "sasl_username", "aws_access_key_id")
    URL_KEYS = {"url", "uri", "dsn", "jdbc_url", "database_url", "redis_url", "endpoint", "s3_endpoint"}

    # Chinese freeform keys -> canonical kv keys. Longest suffix wins, so
    # "wifi密码" and "管理密码" both resolve to "password".
    CHINESE_KEY_ALIASES = {
        "密码": "password", "口令": "password", "密碼": "password",
        "密码是": "password", "密码为": "password", "序列号": "serial_number", "序列號": "serial_number",
        "授权码": "password", "激活码": "password", "提取码": "password",
        "兑换码": "password", "卡密": "password", "购买码": "password",
        "秘钥": "secret_key", "密钥": "secret_key", "访问密钥": "secret_key",
        "账号": "username", "账户": "username", "帐号": "username",
        "用户名": "username", "用户": "username", "邮箱": "email",
        "网址": "url", "链接": "url", "地址": "url",
        "主机": "host", "端口": "port", "数据库": "database",
        "服务": "service", "环境": "env", "主题": "topic",
        "名称": "item_label",
    }
    # Natural-language phrases like "密码是 xxx" that carry no kv separator.
    # Ordered: a labeled Secret Key wins over an Access Key in the same paste
    # (chat-style aksk handoffs expect the SK as the primary secret).
    NL_SECRET_VALUE = r"[「『\"']?([^\s，。；;，！？\"'（）「」『』【】]+)"
    NL_SECRET_PATTERNS = (
        re.compile(r"(?:secret[\s\-]?key|secretkey|\bsk\b|密钥|秘钥)\s*[^：:=＝\n]{0,16}?(?:是|为|:|：|=|＝)\s*\s*(?:这个)?\s*(?:[→:>～—-]+\s*)?" + NL_SECRET_VALUE, re.IGNORECASE),
        re.compile(r"(?:secret[\s\-]?key|secretkey|\bsk\b|密钥|秘钥)\s*[:：=＝]\s*" + NL_SECRET_VALUE, re.IGNORECASE),
        re.compile(r"(?:passw(?:ord)?|passwd|pwd|密码|口令|密碼)\s*[^：:=＝\n]{0,16}?(?:是|为|:|：|=|＝)\s*\s*(?:这个)?\s*(?:[→:>～—-]+\s*)?" + NL_SECRET_VALUE, re.IGNORECASE),
        re.compile(r"(?:passw(?:ord)?|passwd|pwd|密码|口令|密碼)\s*[:：=＝]\s*" + NL_SECRET_VALUE, re.IGNORECASE),
        re.compile(r"(?:token|令牌)\s*[^：:=＝\n]{0,16}?(?:是|为|:|：|=|＝)\s*" + NL_SECRET_VALUE, re.IGNORECASE),
        re.compile(r"(?:access[\s\-]?key|accesskey|\bak\b)\s*[^：:=＝\n]{0,16}?(?:是|为|:|：|=|＝)\s*" + NL_SECRET_VALUE, re.IGNORECASE),
        re.compile(r"(?:购买码|授权码|激活码|提取码|兑换码|卡密|口令)\s*[^：:=＝\n]{0,16}?(?:是|为|:|：|=|＝)\s*\s*(?:这个)?\s*(?:[→:>～—-]+\s*)?" + NL_SECRET_VALUE, re.IGNORECASE),
        # keyword + bare whitespace + value ("初始密码 Xf4@Pk8#Rs2"), with the
        # colon-less novice style "密码 Sj3Ka7$Lp8"
        re.compile(r"(?:passw(?:ord)?|passwd|pwd|密码|口令|密碼|购买码|授权码|激活码|提取码|兑换码|卡密)\s+(?:她|他|它)?(?:是|为)?\s*" + NL_SECRET_VALUE, re.IGNORECASE),
        # glued value with no separator at all ("密码20010515", "账号admin")
        re.compile(r"(?:passw(?:ord)?|passwd|pwd|密码|口令|密碼|购买码|授权码|激活码|提取码|兑换码|卡密)([A-Za-z0-9][A-Za-z0-9@#$%^&*!?+_\-=]{3,})"),
    )
    # The same phrases, built for redaction rather than extraction. The glued
    # form's `passw(?:ord)?` backtracks: on `password=[REDACTED]` it gives up
    # "ord" and reads "ord=" as the value, chewing half the keyword off on
    # every pass. `password|passw(?!ord)` cannot.
    NL_REDACT_PATTERNS = tuple(
        re.compile(pattern.pattern.replace("passw(?:ord)?", "password|passw(?!ord)"), pattern.flags)
        for pattern in NL_SECRET_PATTERNS
    )
    # Values that are really instructions to the reader, not passwords
    # ("密码给你 收好" must not store "给你").
    NL_VALUE_STOPWORDS = {
        "给你", "给你了", "发你", "发你了", "收好", "记好", "记一下", "记住了",
        "保存好", "备份好", "别弄丢", "别外传", "尽快改", "及时修改", "你们",
        "自己连", "看好", "更新了", "修改了", "重置了", "改好了", "同上", "见群公告", "为空", "空",
        "is", "was", "your", "my", "env", "reset", "expired", "changed", "forgot", "see", "ask", "true", "false",
        "yes", "no", "on", "off", "none", "null", "tbd", "n/a", "[redacted]", "<password>", "your_password",
    }
    # Same natural-language style for non-secret keys ("账号是 pm_growth").
    NL_KV_RE = re.compile(
        r"(密码|口令|密碼|密钥|秘钥|授权码|激活码|提取码|兑换码|卡密|账号|帐号|账户|用户名|用户|邮箱|网址|链接|地址)(?:是|为)\s*[「『\"']?([^\s，。；;！？\"'（()）]+)"
    )
    # kv line: key may be CJK, separators cover half/full-width colon and equals.
    # Values may legitimately contain commas (kafka brokers, host lists).
    KV_PAIR_RE = re.compile(
        r"(?<![\u4e00-\u9fffA-Za-z0-9_\-.])"
        r"([\u4e00-\u9fffA-Za-z_][\u4e00-\u9fffA-Za-z0-9_\-.]*)\s*[:：=＝]\s*"
        r"(\"[^\"]+\"|'[^']+'|[^\s]+)"
    )
    URI_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.IGNORECASE)

    async def enrich_item(
        self,
        provider: ProviderConfig | None,
        item_type: str,
        template_type: str | None,
        name: str | None,
        primary_secret: str,
        notes: str | None,
        tags: list[str],
        fields: list[VaultFieldPayload],
        totp_seed: str | None = None,
    ) -> EnrichedItem:
        known = (primary_secret, totp_seed, *(f.value for f in fields if f.hidden))
        # Keep known secrets out of searchable metadata, including manually
        # supplied duplicates. Do not rewrite unrelated hand-written notes.
        item_type = redact_known_secrets(item_type, *known)
        template_type = redact_known_secrets(template_type, *known) if template_type else None
        name = redact_known_secrets(name, *known) if name else None
        notes = redact_known_secrets(notes, *known) if notes else None
        tags = [redact_known_secrets(tag, *known) for tag in tags]
        heuristic = self._heuristic_enrichment(
            item_type=item_type,
            template_type=template_type,
            name=name,
            primary_secret=primary_secret,
            notes=notes,
            tags=tags,
            fields=fields,
        )
        if provider is None:
            return heuristic

        # The model only ever sees the whitelist projection: metadata fields
        # that survive `sanitize_fields`, plus scrubbed name/notes/tags. Raw
        # paste text and `source_excerpt` never enter a prompt.
        payload = {
            "item_type": self.sanitize_free_text(item_type, *known),
            "template_type": self.sanitize_free_text(template_type, *known),
            "name": self.sanitize_free_text(name, *known),
            "notes": self._ai_notes(notes, fields, *known),
            "tags": [self.sanitize_free_text(str(tag), *known) for tag in tags],
            "fields": self._ai_fields(fields, *known),
        }
        try:
            response = await self._chat_completion(
                provider=provider,
                system_prompt=(
                    "You extract vault item metadata without seeing plaintext secrets. "
                    "Return JSON with item_type, template_type, name, notes, tags, fields. "
                    "Each field must include key, label, value, value_type, semantic, hidden, section, order."
                ),
                user_prompt=(
                    "Use only the supplied redacted context. Never infer the secret itself.\n"
                    f"{json.dumps(payload, ensure_ascii=True)}"
                ),
            )
            parsed = json.loads(response)
            if not isinstance(parsed, dict):
                return heuristic
            # Model output is untrusted too: secret-class field keys are
            # dropped and every free-text value is scrubbed before storage.
            merged_fields = self._merge_fields(
                self._llm_fields(parsed.get("fields"), *known),
                heuristic.fields,  # The model may add metadata, never replace user fields.
            )
            return EnrichedItem(
                item_type=self.sanitize_free_text(str(parsed.get("item_type") or heuristic.item_type), *known),
                template_type=self.sanitize_free_text(parsed.get("template_type"), *known) or heuristic.template_type,
                name=self.sanitize_free_text(str(parsed.get("name") or heuristic.name), *known),
                notes=self.sanitize_free_text(str(parsed.get("notes") or heuristic.notes), *known),
                tags=[
                    scrubbed
                    for tag in (parsed.get("tags") if isinstance(parsed.get("tags"), list) else heuristic.tags)
                    if (scrubbed := self.sanitize_free_text(str(tag), *known))
                ],
                fields=merged_fields,
            )
        except Exception as error:
            # Type name only: exception messages can quote prompt or response text.
            logger.warning("AI enrichment failed, using heuristics: %s", type(error).__name__)
            return heuristic

    def sanitize_free_text(self, text: str | None, *secrets: str | None) -> str:
        """Secret scrub of free text: URI credentials go first (structural),
        then secret-class `key: value` pairs and natural-language secret phrases
        lose their value, then any known secret is removed in every encoded
        form. Used for everything derived from a paste (excerpts, derived notes)
        and again at the AI boundary on name / notes / tags."""
        if not text or not isinstance(text, str):
            return ""
        text, _ = scrub_totp_uris(text)
        scrubbed = strip_uri_credentials(text)
        scrubbed = self.redact_secret_values(scrubbed)
        return redact_known_secrets(scrubbed, *secrets)

    def redact_secret_values(self, text: str) -> str:
        """Blank the value of every secret-class `key: value` pair (ASCII and
        Chinese keys, half- and full-width separators) and of every
        natural-language secret phrase ("密码是 xxx", "密码20010515").

        Idempotent by construction: startup maintenance and the AI boundary
        both scrub text that was already scrubbed once, so a second pass must
        leave the text alone."""
        if not text:
            return text
        # URIs, command-line flags, pgpass lines and authorization headers
        # carry secrets in shapes the plain `key: value` scan cannot see.
        text = redact_pgpass(text)
        text = redact_uri_params(text)
        text = redact_cli_secret_flags(text)
        uris = uri_spans(text)

        def inside_uri(position: int) -> bool:
            return any(start <= position < end for start, end in uris)

        spans: list[tuple[int, int]] = []
        for match in self.KV_PAIR_RE.finditer(text):
            # Everything inside a URI was handled above; read as prose, the
            # scheme would become the key and the rest of the URI its value.
            if inside_uri(match.start()):
                continue
            if is_secret_key(self._canonical_key(match.group(1))) or is_secret_key(match.group(1)):
                spans.append(match.span(2))
        for start, end in redact_json_secret_values(text):
            if not inside_uri(start):
                spans.append((start, end))
        for pattern in self.NL_REDACT_PATTERNS:
            for match in pattern.finditer(text):
                if inside_uri(match.start()):
                    continue
                value = match.group(1)
                # A natural-language pattern can stop on a lone separator
                # ("password = x" yields "="); only spans carrying a value count.
                if any(character.isalnum() for character in value):
                    spans.append(match.span(1))
        if not spans:
            return text

        merged: list[list[int]] = []
        for start, end in sorted(spans):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        chunks = []
        previous = 0
        for start, end in merged:
            chunks.extend((text[previous:start], REDACTED))
            previous = end
        chunks.append(text[previous:])
        return "".join(chunks)

    def _ai_notes(self, notes: str | None, fields: list[VaultFieldPayload], *known: str | None) -> str:
        # Legacy raw-paste records can reuse the first part of a scrubbed
        # source excerpt as their local description. Do not forward it via a
        # different field when the owner opts into model-assisted search.
        if not notes or any(f.key == "source_excerpt" and f.value.startswith(notes) for f in fields):
            return ""
        return self.sanitize_free_text(notes, *known)

    def _ai_fields(self, fields: list[VaultFieldPayload], *secrets: str | None) -> list[dict[str, str]]:
        """Whitelist projection of record fields for AI context: metadata keys
        only, values scrubbed. This is the hard boundary — a field under any
        other key is dropped even when its value looks harmless."""
        projected: list[dict[str, str]] = []
        for field in fields:
            key = (field.key or "").strip().lower()
            if field.hidden or key not in AI_METADATA_FIELD_KEYS or is_secret_key(key) or is_secret_key(field.semantic):
                continue
            value = self.sanitize_free_text(field.value, *secrets)
            if value:
                projected.append({"key": key, "value": value})
        return projected

    def _llm_fields(self, raw_fields: object, *known: str | None) -> list[VaultFieldPayload]:
        """Fields proposed by the model: secret-class keys are refused outright,
        the rest keep their shape but never carry a known secret."""
        if not isinstance(raw_fields, list):
            return []
        accepted: list[VaultFieldPayload] = []
        for item in raw_fields:
            if not isinstance(item, dict) or is_secret_key(str(item.get("key"))) or is_secret_key(str(item.get("semantic") or "")):
                continue
            try:
                field = VaultFieldPayload(**item)
            except (ValidationError, TypeError):
                continue
            key = field.key.strip().lower()
            if (field.hidden or not key or key == "source_excerpt" or is_secret_key(field.label)
                    or self.sanitize_free_text(key, *known) != key or redact_known_secrets(field.key, *known) != field.key):
                continue
            for attr in ("label", "value", "section", "value_type", "semantic"):
                text = getattr(field, attr)
                if text:
                    setattr(field, attr, self.sanitize_free_text(text, *known))
            accepted.append(field)
        return accepted

    def parse_pasted_secret(self, pasted_text: str | None) -> ParsedPastedSecret:
        raw = (pasted_text or "").strip()
        kv_pairs = self._extract_key_values(raw)
        secret = self._extract_secret(kv_pairs, raw)
        if secret is not None and self._is_placeholder(secret):
            secret = None
        redacted_excerpt = self._redact_excerpt(raw, secret)
        # Secrets can themselves contain product names. Classify only the
        # scrubbed context and field labels, so the type cannot reflect them.
        template_type = self._detect_template_type((redacted_excerpt or "").lower(), kv_pairs)
        item_type = "login" if template_type == "account" else "secret"

        fields: list[VaultFieldPayload] = []
        tags = [template_type] if template_type else ["custom"]

        if template_type == "redis":
            fields.extend(self._parse_redis_fields(raw, kv_pairs))
        elif template_type == "database":
            fields.extend(self._parse_database_fields(raw, kv_pairs, redacted_excerpt or ""))
        elif template_type == "s3":
            fields.extend(self._parse_s3_fields(kv_pairs))
        elif template_type == "kafka":
            fields.extend(self._parse_kafka_fields(kv_pairs))
        elif template_type == "aksk":
            fields.extend(self._parse_aksk_fields(kv_pairs))
        elif template_type == "account":
            fields.extend(self._parse_account_fields(kv_pairs))
        else:
            fields.extend(self._parse_generic_fields(kv_pairs))

        username = self._lookup_value(kv_pairs, self.USERNAME_KEYS)
        if username and not any(field.key == "username" for field in fields):
            fields.insert(0, self._field("username", "Username", username, semantic="username", section="Auth", order=0))

        if redacted_excerpt and not any(field.key == "source_excerpt" for field in fields):
            fields.append(
                self._field(
                    "source_excerpt",
                    "Source Excerpt",
                    redacted_excerpt[:240],
                    semantic="source_excerpt",
                    section="Metadata",
                    order=999,
                )
            )

        # A "名称：xxx" line is the user's own label — it should become the title
        # just like a manually entered name would.
        user_label = (kv_pairs.get("item_label") or "").strip()
        name = user_label[:32] if 2 <= len(user_label) <= 32 else self._derive_name(template_type, kv_pairs, fields)
        notes = self._derive_notes(template_type, kv_pairs, redacted_excerpt)
        return ParsedPastedSecret(
            item_type=item_type,
            template_type=template_type,
            primary_secret=secret,
            name=name,
            notes=notes,
            tags=list(dict.fromkeys(tags)),
            fields=self._merge_fields(fields, []),
            redacted_excerpt=redacted_excerpt,
        )

    def sanitize_fields(
        self, fields: list[VaultFieldPayload], primary_secret: str | None, totp_seed: str | None = None,
    ) -> list[VaultFieldPayload]:
        """Strip secret material from client- or parser-supplied fields before
        anything is stored or forwarded: URL-style fields never carry
        credentials, no field echoes the primary secret in any encoded form,
        free-text excerpts get the full scrub, and a secret-class key marks the
        field `hidden` so clients conceal it and the AI whitelist drops it."""
        sanitized = []
        for field in fields:
            hidden = field.hidden or is_secret_key(field.key) or is_secret_key(field.semantic)
            # A deliberately concealed value is an opaque credential, not
            # prose. A token beginning with "password=" must round-trip.
            if hidden and field.key.lower() not in self.URL_KEYS and field.value_type.lower() != "url":
                value, _ = scrub_totp_uris(field.value)
                value = redact_known_secrets(value, totp_seed)
            else:
                value = self.sanitize_free_text(field.value, primary_secret, totp_seed)
            sanitized.append(field.model_copy(update={"value": value, "hidden": hidden}))

        # Labels, sections and semantic hints are all stored in metadata too.
        hidden_values = [f.value for f in sanitized if f.hidden and f.value and f.value != REDACTED]
        known = (primary_secret, totp_seed, *hidden_values)
        for field in sanitized:
            if not field.hidden:
                field.value = redact_known_secrets(field.value, *hidden_values)
            for attr in ("key", "label", "section", "value_type", "semantic"):
                text = getattr(field, attr)
                if text:
                    # A one-character password must not rename identifiers
                    # such as "database" or change a URL's rendering type.
                    matches = (s for s in known if s and (len(s) >= 4 or text == s))
                    setattr(field, attr, redact_known_secrets(text, *matches))
        return sanitized

    async def rerank_candidates(
        self,
        provider: ProviderConfig | None,
        query: str,
        candidates: list[VaultRecord],
    ) -> list[tuple[str, str]]:
        if not candidates:
            return []

        if provider is None:
            return self._heuristic_rerank(query, candidates)

        # A pasted password that did not match a fingerprint (typo, or a secret
        # that simply is not in this vault) falls through to this path. It must
        # not be handed to a model as "the query": rank locally instead.
        if (self._looks_like_secret(query) or self.sanitize_free_text(query) != query
                or any(not item.allows_ai_metadata for item in candidates)):
            return self._heuristic_rerank(query, candidates)

        # Same whitelist projection as enrichment (see `_ai_render`).
        rendered = []
        for candidate in candidates:
            metadata = self._ai_render(candidate, query)
            if metadata is None:
                return self._heuristic_rerank(query, candidates)
            rendered.append(metadata)
        try:
            response = await self._chat_completion(
                provider=provider,
                system_prompt=(
                    "You rank vault search candidates using only descriptions and metadata. "
                    "Return JSON object with key results, where results is an ordered array of "
                    "objects shaped like {id, reason}."
                ),
                user_prompt=f"Query: {query}\nCandidates: {json.dumps(rendered, ensure_ascii=True)}",
            )
            parsed = json.loads(response)
            # Accept a ranking only. Ignore invented IDs, repeated results
            # and model-supplied free text. Fill omissions by local relevance.
            local = self._heuristic_rerank(query, candidates)
            allowed = dict(local)
            ranked = []
            for item in parsed.get("results", []):
                key = item.get("id")
                if key in allowed:
                    ranked.append((key, "AI semantic match"))
                    del allowed[key]
            return ranked + list(allowed.items())
        except Exception as error:
            logger.warning("AI rerank failed, using local ranking: %s", type(error).__name__)
            return self._heuristic_rerank(query, candidates)

    @staticmethod
    def _looks_like_secret(query: str) -> bool:
        """Keep mixed prose containing a credential-like token local too."""
        return any(AIService._credential_token(text) for text in query.split())

    @staticmethod
    def _credential_token(text: str) -> bool:
        if re.fullmatch(r"[A-Za-z2-7]{16,}={0,6}", text) and any(ch.isdigit() for ch in text):
            return True
        classes = sum(
            (
                any(character.islower() for character in text),
                any(character.isupper() for character in text),
                any(character.isdigit() for character in text),
                any(not character.isalnum() for character in text),
            )
        )
        return len(text) >= 12 and classes >= 3

    def _ai_render(self, record: VaultRecord, query: str) -> dict[str, object] | None:
        """Whitelist projection of one stored record for the rerank prompt. The
        record's own secret is decrypted here only to scrub it (in every
        encoded form) from the metadata about to be sent."""
        _, fields = record.read_fields()
        totp = decrypt_totp(record.totp_encrypted) if record.totp_encrypted else None
        secret = (
            decrypt_password(record.encrypted_password),
            str(totp["secret"]) if totp else None,
            *(field.value for field in fields if field.hidden),
        )
        if (redact_known_secrets(query, *secret) != query
                or (totp and str(totp["secret"]).lower() in query.lower())):
            return None
        tags = []
        for tag in self._stored_tags(record):
            scrubbed = self.sanitize_free_text(tag, *secret)
            if scrubbed:
                tags.append(scrubbed)
        return {
            "id": record.id,
            "item_type": self.sanitize_free_text(record.record_type, *secret),
            "name": self.sanitize_free_text(record.title, *secret),
            "notes": self._ai_notes(record.description, fields, *secret),
            "tags": tags,
            "fields": self._ai_fields(fields, *secret),
        }

    @staticmethod
    def _stored_tags(record: VaultRecord) -> list[str]:
        try:
            tags = json.loads(record.tags or "[]")
        except (TypeError, ValueError):
            return []
        return [str(tag) for tag in tags]

    @classmethod
    def search_document(cls, record: VaultRecord) -> tuple[str, str, str]:
        """Search visible data, never JSON attributes, ciphertext or hidden values."""
        template, fields = fields_from_json(record.fields_json)
        parts = [*cls._stored_tags(record), record.username, record.record_type, template]
        for field in fields:
            if not field.hidden:
                parts.extend((field.key, field.label, field.value))
        metadata = "\n".join(part for part in parts if part)
        return (record.title or "").lower(), (record.description or "").lower(), metadata.lower()

    def query_tokens(self, query: str) -> list[str]:
        """Split a search query into matchable tokens: latin/digit words plus
        Chinese character bigrams (with stop-character grams dropped)."""
        lowered = (query or "").lower()
        tokens: list[str] = []
        seen: set[str] = set()

        def add(token: str) -> None:
            if token and token not in seen:
                seen.add(token)
                tokens.append(token)

        for word in re.findall(r"[a-z0-9][a-z0-9_\-.]+", lowered):
            add(word)
        for segment in re.findall(r"[\u4e00-\u9fff]+", lowered):
            if len(segment) == 1:
                add(segment)
                continue
            for i in range(len(segment) - 1):
                gram = segment[i : i + 2]
                if not re.search(r"[的了是吧呢吗啊嘛哦我你他她它么之乎与跟就也]", gram):
                    add(gram)
        # Bound both the SQL predicate and scoring work for a long query.
        return tokens[:24]

    def _heuristic_rerank(self, query: str, candidates: list[VaultRecord]) -> list[tuple[str, str]]:
        """Token-overlap scoring over title/description/metadata. Metadata only —
        the plaintext secret never participates in ranking."""
        phrase = query.strip().lower()
        tokens = self.query_tokens(phrase)
        hints = [pattern for pattern in _ENVIRONMENT_HINTS if pattern.search(phrase)]

        docs = [self.search_document(candidate) for candidate in candidates]
        doc_count = len(docs)
        weights: dict[str, float] = {}
        for token in tokens:
            df = sum(1 for title, description, meta in docs if token in title or token in description or token in meta)
            if doc_count and df / doc_count > 0.5:
                # Ubiquitous tokens ("密码", "账号") are noise for ranking.
                weights[token] = 0.2
            else:
                weights[token] = 1.0 + 3.0 * (doc_count - df) / max(doc_count, 1)

        scored: list[tuple[int, float, int, str]] = []
        for candidate, (title, description, meta) in zip(candidates, docs, strict=True):
            # An exact title wins even when another record repeats every
            # word in its notes and tags. Preserve the input order on ties.
            if title == phrase:
                match = 3
            elif phrase in title:
                match = 2
            else:
                match = int(phrase in meta.splitlines())
            score = 0.0
            for token in tokens:
                weight = weights[token]
                if token in title:
                    score += 3.0 * weight
                if token in description:
                    score += 2.0 * weight
                if token in meta:
                    score += 1.0 * weight
            context = sum(any(hint.search(part) for part in (title, description, meta)) for hint in hints)
            scored.append((match, score, context, candidate.id))
        scored.sort(key=lambda item: item[:3], reverse=True)
        return [(record_id, "keyword semantic match") for _, _, _, record_id in scored]

    async def _chat_completion(self, provider: ProviderConfig, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        body = await self._post_completion(provider, payload, settings.ai_timeout_seconds)
        return body["choices"][0]["message"]["content"]

    async def forward_chat_completion(self, provider: ProviderConfig, payload: dict) -> dict:
        """AI gateway passthrough: forward an OpenAI-compatible chat
        completion body to the configured upstream using the server's stored
        key. The payload is forwarded as given (the route enforces the
        server-side model); the caller is responsible for audit logging, and
        the response body is returned to the client verbatim."""
        return await self._post_completion(provider, payload, max(settings.ai_timeout_seconds, 60.0))

    @staticmethod
    async def _post_completion(provider: ProviderConfig, payload: dict, timeout: float) -> dict:
        # Revalidate DNS for configurations saved by an older server. Keep
        # the blocking resolver off the request loop.
        await asyncio.to_thread(assert_safe_upstream_url, provider.base_url)
        url = f"{provider.base_url.rstrip('/')}/chat/completions"
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {provider.api_key}"},
                json=payload,
            )
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError("Invalid AI response")
            return body

    def _heuristic_enrichment(
        self,
        item_type: str,
        template_type: str | None,
        name: str | None,
        primary_secret: str,
        notes: str | None,
        tags: list[str],
        fields: list[VaultFieldPayload],
    ) -> EnrichedItem:
        merged_tags = ["vault-item", item_type.lower()]
        if template_type:
            merged_tags.append(template_type.lower())
        merged_tags.extend(tag.lower() for tag in tags)

        title_value = name or self._field_value(fields, "host") or self._field_value(fields, "service") or f"{item_type.title()} item"
        summary_bits = [notes, self._field_value(fields, "username"), self._field_value(fields, "host"), self._field_value(fields, "endpoint"), self._field_value(fields, "database")]
        resolved_notes = notes or " | ".join(bit for bit in summary_bits if bit) or "Imported vault item"

        # `source_excerpt` belongs to the parser alone: it is the one scrubbed
        # free-text field, and nothing here re-derives one from raw input.
        return EnrichedItem(
            item_type=item_type.lower(),
            template_type=template_type,
            name=title_value,
            notes=resolved_notes,
            tags=list(dict.fromkeys(merged_tags)),
            fields=self._merge_fields(list(fields), []),
        )

    def _merge_fields(
        self,
        base_fields: list[VaultFieldPayload],
        override_fields: list[VaultFieldPayload],
    ) -> list[VaultFieldPayload]:
        merged: dict[str, VaultFieldPayload] = {field.key: field for field in base_fields}
        for field in override_fields:
            merged[field.key] = field
        # `key` breaks remaining ties: dict order is randomized per process and
        # must never decide the stored field order.
        return sorted(merged.values(), key=lambda field: (field.section or "", field.order, field.label, field.key))

    def _field_value(self, fields: list[VaultFieldPayload], key: str) -> str | None:
        for field in fields:
            if not field.hidden and (field.key == key or field.semantic == key):
                return field.value or None
        return None

    def _canonical_key(self, key: str) -> str:
        normalized = key.strip().lower().replace("-", "_").replace(".", "_")
        if normalized in self.CHINESE_KEY_ALIASES:
            return self.CHINESE_KEY_ALIASES[normalized]
        for alias, canonical in self.CHINESE_KEY_ALIASES.items():
            if len(alias) >= 2 and normalized.endswith(alias):
                return canonical
        return normalized

    # Match the Swift engine's value boundaries on the legacy raw-paste
    # endpoint. ASCII ! and ? can be inside a password. Quoted and explicit
    # values are literal, while trailing instructions are not credentials.
    _PROSE = re.compile(r"(?:[你我他她它这那就若请别]|记得|千万|务必|然后|之后|如果|如需|下次|不要)[一-鿿]{2}")

    @classmethod
    def _secret_prefix(cls, value: str) -> str:
        tail = re.search(r"[，（。；！？]", value)
        if tail and tail.start() > 0:
            rest = value[tail.end():].rstrip("。，；！？")
            if tail[0] == "（" or re.search(r"[，（。；！？]", rest) or len(re.findall(r"[一-鿿]", rest)) > 6:
                return value[:tail.start()]
        onset = cls._PROSE.search(value, 2)
        return value[:onset.start()] if onset else value

    def _extract_key_values(self, raw: str) -> dict[str, str]:
        pairs: dict[str, str] = {}
        for line in re.split(r"[\n;；]+", raw):
            line = line.strip()
            if not line or PGPASS_LINE_RE.fullmatch(line):
                continue
            # Typographic quotes are common when copying from a rich-text app.
            line = re.sub(r'“([^”]+)”(\s*[:：=＝]\s*)“([^”]+)”', r'\1\2"\3"', line)
            blocked_spans = uri_spans(line) + cli_user_password_spans(line)

            matches = list(self.KV_PAIR_RE.finditer(line)) or [
                # chat-record lines like "账号是 pm_growth 密码 Growth2026" rely on
                # the natural-language form once the kv form misses.
                match
                for match in self.NL_KV_RE.finditer(line)
            ]
            for match in matches:
                if any(start <= match.start() < end for start, end in blocked_spans):
                    continue
                key = self._canonical_key(match.group(1))
                raw_value = match.group(2).strip()
                value = raw_value.strip("'\"")
                if is_secret_key(key) and value == raw_value:
                    value = self._secret_prefix(value)
                    if "应用专用密码" in match.group(1) and (
                        grouped := re.fullmatch(r"[A-Za-z]{4}(?: [A-Za-z]{4}){3}", line[match.start(2):])
                    ):
                        value = grouped[0]
                # First occurrence wins so multi-account pastes keep their first
                # credential block intact instead of overwriting with the last.
                if value and key not in pairs:
                    pairs[key] = value
        return pairs

    def _detect_template_type(self, lowered: str, kv_pairs: dict[str, str]) -> str | None:
        keys = set(kv_pairs)
        if "amqp://" in lowered or "rabbitmq" in lowered or "vhost" in keys:
            return "custom"
        if ("database_url" in keys or "jdbc_url" in keys or "[database]" in lowered
                or "只读库" in lowered or PGPASS_LINE_RE.search(lowered)):
            return "database"
        if "redis" in lowered:
            return "redis"
        if "kafka" in lowered or "brokers" in keys or "sasl_password" in keys or "topic=" in lowered:
            return "kafka"
        if (
            "s3" in lowered
            or "bucket" in keys
            or {"aws_access_key_id", "aws_secret_access_key"} <= keys
            or "s3_endpoint" in keys
            or "对象存储" in lowered
            or "存储桶" in lowered
            or "素材桶" in lowered or "存档桶" in lowered
        ):
            return "s3"
        if (
            any(token in lowered for token in ["postgres", "postgresql://", "mysql", "mariadb", "clickhouse", "oracle", "sqlserver", "jdbc:", "mongodb://", "mongodb+srv://"])
            or "database" in keys
            or "数据库" in lowered
            or ("engine" in keys and kv_pairs.get("engine") not in {"rabbitmq"})
        ):
            return "database"
        if (
            {"access_key", "secret_key"} <= keys
            or {"ak", "sk"} <= keys
            or {"access_key_id", "secret_key"} <= keys
            or {"access_key", "access_key_id"} & keys and "secret_key" in keys
            or "accesskey" in lowered.replace(" ", "").replace("_", "")
            or ("access key" in lowered and "secret" in lowered)
        ):
            return "aksk"
        if (
            any(token in lowered for token in ["github", "gitlab", "slack", "account", "login"])
            or {"service", "account", "email"} & keys
            or ({"user", "username"} & keys and "https://" in lowered and not {"endpoint", "url", "provider"} & keys)
            or ("owner" in keys and "@" in kv_pairs["owner"])
            or any(token in lowered for token in ["网站", "网址", "登录", "登陆", "后台", "门户", "账号", "帐号", "账户", "邮箱", "用户名", "平台", "地址"])
        ):
            return "account"
        return None

    def _is_placeholder(self, value: str) -> bool:
        return (
            value.lower() in self.NL_VALUE_STOPWORDS
            or value.startswith(("${", "$(", "{{"))
            or re.fullmatch(r"[*•]+|x{3,}", value, re.IGNORECASE) is not None
            or re.search(r"妥善保管|请勿|见群公告|统一更换|每月轮换|另行发送", value) is not None
        )

    def _extract_secret(self, kv_pairs: dict[str, str], raw: str) -> str | None:
        if raw.startswith("{"):
            try:
                document = json.loads(raw)
            except (ValueError, RecursionError):
                document = None
            if isinstance(document, dict):
                for key in self.SECRET_KEY_ORDER:
                    value = document.get(key)
                    if isinstance(value, str) and value:
                        return value

        for key in self.SECRET_KEY_ORDER:
            value = kv_pairs.get(key)
            if value:
                return value

        # Namespaced assignments keep their literal value. The presence of
        # an unrelated URL on a different line never enables URL decoding.
        for key, value in kv_pairs.items():
            if key.endswith(("_password", "_passphrase", "_api_key")) and is_secret_key(key):
                return value
        if "code" in kv_pairs and re.search(r"许可|授权|licen[cs]e", raw, re.IGNORECASE):
            return kv_pairs["code"]
        if cli_secret := pasted_cli_secret(raw):
            return cli_secret

        # `.pgpass` has no key names: host:port:database:user:password.
        pgpass_match = PGPASS_LINE_RE.search(raw)
        if pgpass_match:
            return pgpass_match.group(5)

        # Decode only the credential portion of a URI. Preserve literal "+"
        # and percent sequences outside the URI, including .env assignments.
        for userinfo in re.finditer(r"\b([\w+.-]+)://([^/\s?]+)@", raw):
            username, separator, password = userinfo[2].partition(":")
            if separator and password:
                return unquote(password)
            if userinfo[1].lower() in {"redis", "rediss"} and username:
                return unquote(username)
        for start, end in uri_spans(raw):
            uri = raw[start:end]
            for param in re.finditer(r"[?&;]([^=?&#]+)=([^&#\s]+)", uri):
                if self._canonical_key(unquote(param[1])) in self.SECRET_KEYS:
                    return unquote(param[2])

        if "redis_auth" in kv_pairs:
            return kv_pairs["redis_auth"]

        # A path or endpoint is metadata, even when its label mentions a
        # password or token. Keep it out of the prose and bare-value fallback.
        if any(is_secret_key(key) and key.endswith(("_file", "_path", "_url")) for key in kv_pairs):
            return None
        natural_match = self._natural_language_secret(raw)
        if natural_match:
            return natural_match

        next_line_match = self._next_line_secret(raw)
        if next_line_match:
            return next_line_match

        return self._bare_text_secret(raw)

    def _plausible_secret_value(self, value: str | None) -> str | None:
        if not value:
            return None
        candidate = value.strip().strip("'\"")
        if not candidate:
            return None
        if candidate in self.NL_VALUE_STOPWORDS:
            return None
        if not re.search(r"[A-Za-z0-9]", candidate):
            # Pure-CJK passwords are common for novice users ("菜篮子记个账"),
            # but pronoun-led phrases are instructions, not secrets.
            if len(candidate) < 4 or re.match(r"[你我他她它您]", candidate):
                return None
        return candidate

    def _natural_language_secret(self, raw: str) -> str | None:
        for pattern in self.NL_REDACT_PATTERNS:
            match = pattern.search(raw)
            if match:
                plausible = self._plausible_secret_value(match.group(1))
                if plausible:
                    return self._secret_prefix(plausible)
        return None

    def _next_line_secret(self, raw: str) -> str | None:
        """Chat handoff style: the keyword ends a line, the secret is the next line."""
        keyword_re = re.compile(r"(?:密码|口令|密碼|密钥|秘钥|secret[\s\-]?key|access[\s\-]?key|token|授权码|提取码|激活码|兑换码|卡密|购买码)[^：:=＝\n]*$", re.IGNORECASE)
        lines = raw.splitlines()
        for index, line in enumerate(lines[:-1]):
            if keyword_re.search(line.rstrip()):
                for candidate in lines[index + 1 :]:
                    candidate = candidate.strip()
                    if not candidate:
                        continue
                    if len(candidate.split()) == 1 and len(candidate) <= 72:
                        return candidate.strip("'\"")
                    break
        return None

    def _bare_text_secret(self, raw: str) -> str | None:
        """Novice flow: the paste is just the password itself ("hg_6688@2026")."""
        text = raw.strip()
        if not text or len(text) > 72:
            return None
        if self.URI_SCHEME_RE.match(text) or self.KV_PAIR_RE.search(text) or text.startswith(("ssh-", "ecdsa-")):
            return None
        if not re.search(r"[A-Za-z0-9]", text):
            return None
        tokens = text.split()
        if len(tokens) == 1:
            return text
        # "商城名 hg_6688@2026": label + credential, where the credential is the
        # longer alphanumeric-mixed token.
        if len(tokens) == 2:
            first, second = tokens
            candidate = second if len(second) >= len(first) else first
            if len(candidate) >= 6 and re.search(r"[A-Za-z]", candidate) and re.search(r"\d", candidate):
                return candidate
        return None

    def _parse_redis_fields(self, raw: str, kv_pairs: dict[str, str]) -> list[VaultFieldPayload]:
        fields: list[VaultFieldPayload] = []
        redis_url = re.search(r"redis://(?:(?P<username>[^:@/\s]+):)?(?P<secret>[^@/\s]+)@(?P<host>[^:/\s]+):(?P<port>\d+)(?:/(?P<db>\d+))?", raw, re.IGNORECASE)
        if redis_url:
            if redis_url.group("username"):
                fields.append(self._field("username", "Username", redis_url.group("username"), semantic="username", section="Auth", order=0))
            fields.append(self._field("host", "Host", redis_url.group("host"), semantic="host", section="Connection", order=1))
            fields.append(self._field("port", "Port", redis_url.group("port"), value_type="number", semantic="port", section="Connection", order=2))
            if redis_url.group("db"):
                fields.append(self._field("db", "Database", redis_url.group("db"), value_type="number", semantic="database", section="Connection", order=3))
            fields.append(self._field("url", "URL", redis_url.group(0), value_type="url", semantic="uri", section="Connection", order=4))
            return fields

        if host := self._lookup_value(kv_pairs, {"host", "hostname"}):
            fields.append(self._field("host", "Host", host, semantic="host", section="Connection", order=1))
        if port := self._lookup_value(kv_pairs, {"port"}):
            fields.append(self._field("port", "Port", port, value_type="number", semantic="port", section="Connection", order=2))
        if db := self._lookup_value(kv_pairs, {"db", "database"}):
            fields.append(self._field("db", "Database", db, value_type="number", semantic="database", section="Connection", order=3))
        if url := self._lookup_value(kv_pairs, {"url", "redis_url"}):
            fields.append(self._field("url", "URL", url, value_type="url", semantic="uri", section="Connection", order=4))
        return fields

    def _parse_database_fields(self, raw: str, kv_pairs: dict[str, str], context: str) -> list[VaultFieldPayload]:
        fields: list[VaultFieldPayload] = []
        engine = self._lookup_value(kv_pairs, {"engine", "driver"}) or self._detect_database_engine(context.lower())
        if engine:
            fields.append(self._field("engine", "Engine", engine, semantic="engine", section="Connection", order=1))
        if host := self._lookup_value(kv_pairs, {"host", "hostname"}):
            fields.append(self._field("host", "Host", host, semantic="host", section="Connection", order=2))
        if port := self._lookup_value(kv_pairs, {"port"}):
            fields.append(self._field("port", "Port", port, value_type="number", semantic="port", section="Connection", order=3))
        if database := self._lookup_value(kv_pairs, {"database", "dbname", "db"}):
            fields.append(self._field("database", "Database", database, semantic="database", section="Connection", order=4))

        url_value = self._lookup_value(kv_pairs, self.URL_KEYS)
        if not url_value:
            uri_match = re.search(r"((?:postgresql|postgres|mysql|mariadb|clickhouse|mongodb(?:\+srv)?)://[^\s]+)", raw, re.IGNORECASE)
            if uri_match:
                url_value = uri_match.group(1)
        if url_value:
            try:
                parsed = urlparse(url_value)
            except ValueError:
                return fields
            if parsed.hostname and not any(field.key == "host" for field in fields):
                fields.append(self._field("host", "Host", parsed.hostname, semantic="host", section="Connection", order=2))
            try:
                parsed_port = parsed.port
            except ValueError:
                parsed_port = None
            if parsed_port and not any(field.key == "port" for field in fields):
                fields.append(self._field("port", "Port", str(parsed_port), value_type="number", semantic="port", section="Connection", order=3))
            if parsed.path and parsed.path != "/" and not any(field.key == "database" for field in fields):
                fields.append(self._field("database", "Database", parsed.path.removeprefix("/"), semantic="database", section="Connection", order=4))
            if parsed.username and not any(field.key == "username" for field in fields):
                fields.append(self._field("username", "Username", parsed.username, semantic="username", section="Auth", order=0))
        return fields

    def _parse_s3_fields(self, kv_pairs: dict[str, str]) -> list[VaultFieldPayload]:
        fields: list[VaultFieldPayload] = []
        if endpoint := self._lookup_value(kv_pairs, {"endpoint", "s3_endpoint", "url", "host"}):
            fields.append(self._field("endpoint", "Endpoint", endpoint, value_type="url", semantic="endpoint", section="Connection", order=1))
        if bucket := self._lookup_value(kv_pairs, {"bucket"}):
            fields.append(self._field("bucket", "Bucket", bucket, semantic="bucket", section="Connection", order=2))
        if access_key := self._lookup_value(kv_pairs, {"access_key", "ak", "aws_access_key_id"}):
            fields.append(self._field("access_key", "Access Key", access_key, semantic="access_key", section="Auth", order=3))
        if region := self._lookup_value(kv_pairs, {"region", "aws_default_region"}):
            fields.append(self._field("region", "Region", region, semantic="region", section="Connection", order=4))
        return fields

    def _parse_kafka_fields(self, kv_pairs: dict[str, str]) -> list[VaultFieldPayload]:
        fields: list[VaultFieldPayload] = []
        if brokers := self._lookup_value(kv_pairs, {"brokers", "bootstrap_servers", "bootstrap"}):
            fields.append(self._field("brokers", "Brokers", brokers, semantic="brokers", section="Connection", order=1))
        if mechanism := self._lookup_value(kv_pairs, {"mechanism", "sasl_mechanism"}):
            fields.append(self._field("mechanism", "Mechanism", mechanism, semantic="mechanism", section="Auth", order=2))
        if topic := self._lookup_value(kv_pairs, {"topic"}):
            fields.append(self._field("topic", "Topic", topic, semantic="topic", section="Connection", order=3))
        if username := self._lookup_value(kv_pairs, {"sasl_username", "username", "user"}):
            fields.append(self._field("username", "Username", username, semantic="username", section="Auth", order=0))
        return fields

    def _parse_aksk_fields(self, kv_pairs: dict[str, str]) -> list[VaultFieldPayload]:
        fields: list[VaultFieldPayload] = []
        if provider := self._lookup_value(kv_pairs, {"provider", "cloud"}):
            fields.append(self._field("provider", "Provider", provider, semantic="provider", section="Details", order=1))
        if access_key := self._lookup_value(kv_pairs, {"access_key", "ak"}):
            fields.append(self._field("access_key", "Access Key", access_key, semantic="access_key", section="Auth", order=2))
        if scope := self._lookup_value(kv_pairs, {"scope", "project", "tenant"}):
            fields.append(self._field("scope", "Scope", scope, semantic="scope", section="Details", order=3))
        if region := self._lookup_value(kv_pairs, {"region"}):
            fields.append(self._field("region", "Region", region, semantic="region", section="Details", order=4))
        return fields

    def _parse_account_fields(self, kv_pairs: dict[str, str]) -> list[VaultFieldPayload]:
        fields: list[VaultFieldPayload] = []
        if service := self._lookup_value(kv_pairs, {"service", "site", "provider"}):
            fields.append(self._field("service", "Service", service, semantic="service", section="Login", order=1))
        if account := self._lookup_value(kv_pairs, {"account", "email", "user", "username"}):
            fields.append(self._field("account", "Account", account, semantic="account", section="Login", order=2))
        if url := self._lookup_value(kv_pairs, {"url", "site_url", "uri"}):
            fields.append(self._field("url", "URL", url, value_type="url", semantic="uri", section="Login", order=3))
        return fields

    def _parse_generic_fields(self, kv_pairs: dict[str, str]) -> list[VaultFieldPayload]:
        fields: list[VaultFieldPayload] = []
        order = 1
        for key, value in kv_pairs.items():
            if key in self.SECRET_KEYS:
                continue
            if key in self.URL_KEYS:
                value_type = "url"
            elif key in {"port"}:
                value_type = "number"
            else:
                value_type = "text"
            fields.append(self._field(key, key.replace("_", " ").title(), value, value_type=value_type, semantic=key, section="Details", order=order))
            order += 1
        return fields

    def _derive_name(self, template_type: str | None, kv_pairs: dict[str, str], fields: list[VaultFieldPayload]) -> str | None:
        target = self._lookup_value(kv_pairs, {"service", "bucket", "host", "database", "account", "provider"})
        if template_type == "database" and target:
            engine = self._lookup_value(kv_pairs, {"engine", "driver"}) or self._field_value(fields, "engine")
            if engine:
                return f"{engine.upper()} {target}"
        if template_type and target:
            return f"{template_type.upper()} {target}"
        if template_type:
            return template_type.upper()
        if target:
            return target
        host = next((field.value for field in fields if field.key == "host"), None)
        return host

    def _derive_notes(self, template_type: str | None, kv_pairs: dict[str, str], redacted_excerpt: str | None) -> str | None:
        env = self._lookup_value(kv_pairs, {"env", "environment", "namespace"})
        target = self._lookup_value(kv_pairs, {"service", "bucket", "database", "topic", "host"})
        parts = [part for part in [env, target] if part]
        if template_type and parts:
            return f"{template_type.upper()} credential for {' / '.join(parts)}"
        if redacted_excerpt:
            return redacted_excerpt[:140]
        return None

    def _detect_database_engine(self, lowered: str) -> str | None:
        for engine in ["postgres", "postgresql", "mysql", "mariadb", "clickhouse", "oracle", "sqlserver", "mongodb"]:
            if engine in lowered:
                return "postgres" if engine == "postgresql" else engine
        return None

    def _lookup_value(self, kv_pairs: dict[str, str], keys: set[str]) -> str | None:
        order = self.USERNAME_KEY_ORDER if keys is self.USERNAME_KEYS else sorted(keys)
        for key in order:
            value = kv_pairs.get(key)
            if value:
                return value
        return None

    def _redact_excerpt(self, raw: str, secret: str | None) -> str | None:
        """Scrubbed excerpt of the paste, kept only for semantic recall. The
        full `sanitize_free_text` pass applies: URI credentials, secret-class
        `key: value` pairs, natural-language secret phrases and the primary
        secret in every encoded form all disappear."""
        excerpt = raw.strip()
        if not excerpt:
            return None
        return self.sanitize_free_text(excerpt, secret)

    def _field(
        self,
        key: str,
        label: str,
        value: str,
        *,
        value_type: str = "text",
        semantic: str | None = None,
        section: str | None = None,
        order: int = 0,
    ) -> VaultFieldPayload:
        return VaultFieldPayload(
            key=key,
            label=label,
            value=value,
            value_type=value_type,
            semantic=semantic,
            hidden=False,
            section=section,
            order=order,
        )


ai_service = AIService()
