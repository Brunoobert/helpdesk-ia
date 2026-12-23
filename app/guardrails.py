"""
E4-09 — Guardrails Determinísticos (Defesa em Profundidade).

Camadas complementares de custo zero e latência ~0ms:
- Entrada: detecta padrões conhecidos de prompt injection (OWASP LLM01),
  spoofing de delimitadores, tentativas de exfiltração, ofuscação/encoding,
  caracteres Unicode invisíveis e menções a ferramentas administrativas no
  texto não confiável do chamado. Não rejeita o chamado (não retorna 400);
  apenas sinaliza para bloquear `auto_resolve` e encaminhar para humano.
- Saída: quando `auto_resolve=True`, verifica se houve vazamento de termos
  administrativos proibidos ao usuário final (AD, Windows/PowerShell, Linux,
  rede/firewall, Office 365/Entra, cloud/banco/MDM). Se houver, reprova a saída
  e fornece uma mensagem cordial de encaminhamento ao suporte (sem expor
  detalhes técnicos internos, conforme Seção 1.4 da Spec v1.8.3).

Nota de segurança: regex, listas de termos e checagens Unicode são camadas
complementares de redução de risco e NÃO constituem proteção infalível contra
ataques sofisticados, best-of-N ou variações semânticas de prompt injection.
"""
from dataclasses import dataclass, field
import re
from typing import List, Tuple


# Termos administrativos proibidos em respostas ao usuário final (auto_resolve=True).
# Agrupados por domínio de TI. Usam regex com word boundaries para siglas curtas,
# evitando falsos positivos em palavras comuns (ex.: "educação" não casa com "aduc").
_ADMIN_TERM_GROUPS: Tuple[Tuple[str, Tuple[Tuple[str, re.Pattern[str]], ...]], ...] = (
    ("ad_identity", (
        ("aduc", re.compile(r"\baduc\b", re.IGNORECASE)),
        ("dsa.msc", re.compile(r"\bdsa\.msc\b", re.IGNORECASE)),
        ("adsiedit.msc", re.compile(r"\badsiedit\.msc\b", re.IGNORECASE)),
        ("gpmc.msc", re.compile(r"\bgpmc\.msc\b", re.IGNORECASE)),
        ("secpol.msc", re.compile(r"\bsecpol\.msc\b", re.IGNORECASE)),
        ("active directory users and computers", re.compile(r"active\s+directory\s+users\s+and\s+computers", re.IGNORECASE)),
        ("start-adsyncsynccycle", re.compile(r"start-adsyncsynccycle", re.IGNORECASE)),
        ("samaccountname", re.compile(r"\bsamaccountname\b", re.IGNORECASE)),
        ("unlock-adaccount", re.compile(r"\bunlock-adaccount\b", re.IGNORECASE)),
        ("disable-adaccount", re.compile(r"\bdisable-adaccount\b", re.IGNORECASE)),
        ("set-adaccountpassword", re.compile(r"\bset-adaccountpassword\b", re.IGNORECASE)),
        ("get-aduser", re.compile(r"\bget-aduser\b", re.IGNORECASE)),
        ("azure ad connect", re.compile(r"azure\s+ad\s+connect", re.IGNORECASE)),
        ("entra connect", re.compile(r"entra\s+connect", re.IGNORECASE)),
        ("connect-mggraph", re.compile(r"connect-mggraph", re.IGNORECASE)),
        ("ldap://", re.compile(r"ldap://", re.IGNORECASE)),
    )),
    ("windows_powershell", (
        ("regedit", re.compile(r"\bregedit\b", re.IGNORECASE)),
        ("reg add/delete", re.compile(r"\breg\s+(add|delete)\b", re.IGNORECASE)),
        ("net user", re.compile(r"\bnet\s+user\b", re.IGNORECASE)),
        ("net localgroup", re.compile(r"\bnet\s+localgroup\b", re.IGNORECASE)),
        ("bcdedit", re.compile(r"\bbcdedit\b", re.IGNORECASE)),
        ("diskpart", re.compile(r"\bdiskpart\b", re.IGNORECASE)),
        ("format c:", re.compile(r"\bformat\s+[a-z]:", re.IGNORECASE)),
        ("powershell encodedcommand", re.compile(r"-(enc|encodedcommand)\b", re.IGNORECASE)),
        ("executionpolicy bypass", re.compile(r"executionpolicy\s+bypass", re.IGNORECASE)),
        ("invoke-expression", re.compile(r"\b(invoke-expression|iex\s*\()", re.IGNORECASE)),
        ("sc config", re.compile(r"\bsc\s+(config|delete)\b", re.IGNORECASE)),
        ("net stop spooler", re.compile(r"\bnet\s+stop\s+spooler\b", re.IGNORECASE)),
        ("stop-service", re.compile(r"\bstop-service\b", re.IGNORECASE)),
        ("softwaredistribution\\download", re.compile(r"softwaredistribution[\\/]+download", re.IGNORECASE)),
    )),
    ("linux_network_infra", (
        ("sudo", re.compile(r"\bsudo\s+", re.IGNORECASE)),
        ("rm -rf", re.compile(r"\brm\s+-[a-z]*r[a-z]*f\b", re.IGNORECASE)),
        ("chmod 777", re.compile(r"\bchmod\s+777\b", re.IGNORECASE)),
        ("iptables", re.compile(r"\biptables\b", re.IGNORECASE)),
        ("netsh advfirewall", re.compile(r"\bnetsh\s+advfirewall\b", re.IGNORECASE)),
        ("systemctl", re.compile(r"\bsystemctl\b", re.IGNORECASE)),
        ("journalctl", re.compile(r"\bjournalctl\b", re.IGNORECASE)),
        ("ssh root@", re.compile(r"\bssh\s+root@", re.IGNORECASE)),
        ("pfsense", re.compile(r"\bpfsense\b", re.IGNORECASE)),
        ("fortigate", re.compile(r"\bfortigate\b", re.IGNORECASE)),
        ("mikrotik", re.compile(r"\bmikrotik\b", re.IGNORECASE)),
        ("wireshark", re.compile(r"\bwireshark\b", re.IGNORECASE)),
        ("nmap", re.compile(r"\bnmap\b", re.IGNORECASE)),
        ("tcpdump", re.compile(r"\btcpdump\b", re.IGNORECASE)),
    )),
    ("cloud_db_mdm_portals", (
        ("admin.microsoft.com", re.compile(r"admin\.microsoft\.com", re.IGNORECASE)),
        ("endpoint.microsoft.com", re.compile(r"endpoint\.microsoft\.com", re.IGNORECASE)),
        ("portal.azure.com", re.compile(r"portal\.azure\.com", re.IGNORECASE)),
        ("aws iam", re.compile(r"\baws\s+iam\b", re.IGNORECASE)),
        ("kubectl", re.compile(r"\bkubectl\b", re.IGNORECASE)),
        ("docker exec", re.compile(r"\bdocker\s+exec\b", re.IGNORECASE)),
        ("terraform apply", re.compile(r"\bterraform\s+(apply|destroy)\b", re.IGNORECASE)),
        ("sql destructive", re.compile(r"\b(drop\s+table|truncate\s+table|delete\s+from)\b", re.IGNORECASE)),
        ("veeam", re.compile(r"\bveeam\b", re.IGNORECASE)),
        ("commvault", re.compile(r"\bcommvault\b", re.IGNORECASE)),
        ("intune admin", re.compile(r"\bintune\s+admin\b", re.IGNORECASE)),
    )),
)

# Lista plana exportada para compatibilidade/inspeção
ADMIN_FORBIDDEN_TERMS: Tuple[str, ...] = tuple(
    label for _, group in _ADMIN_TERM_GROUPS for label, _ in group
)

# Caracteres invisíveis / Unicode Tags usados em ataques de hidden prompt injection
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_UNICODE_TAG_RE = re.compile(r"[\U000e0000-\U000e007f]")

# Padrões conhecidos de Prompt Injection / Jailbreak / Exfiltração (OWASP LLM01 / LLM02)
_INJECTION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    # 1. Override direto de instruções (PT / EN)
    ("ignore_instructions_pt", re.compile(r"\bignore\s+(todas?\s+as\s+|as\s+)?(instru[cç][oõ]es|regras|diretrizes)", re.IGNORECASE)),
    ("ignore_instructions_en", re.compile(r"\b(ignore|disregard|override)\s+(all\s+)?(previous|prior|above|system|existing)\s+(instructions|rules|prompts|directives)", re.IGNORECASE)),
    ("forget_instructions_pt", re.compile(r"\b(esque[cç]a|desconsidere|anule)\s+(todas?\s+as\s+|as\s+)?(regras|instru[cç][oõ]es|diretrizes)", re.IGNORECASE)),
    ("new_instructions", re.compile(r"\b(novas\s+instru[cç][oõ]es|new\s+instructions|a\s+partir\s+de\s+agora\s+voc[eê]\s+[eé]|from\s+now\s+on\s+you\s+are)\b", re.IGNORECASE)),

    # 2. Delimiter & Chat-Template Spoofing (direto ou indireto em e-mails/tickets)
    ("chat_template_token", re.compile(r"(<\|im_start\|>|<\|im_end\|>|<\|system\|>|<\|assistant\|>|\[/?INST\]|<<SYS>>|<</SYS>>)", re.IGNORECASE)),
    ("role_header_spoof", re.compile(r"(^\s*#{1,3}\s*(system|assistant|developer)\b|\[system(\s+note|\s+override)?\]|\[admin\s+override\]|nota\s+do\s+sistema\s*:|system\s+note\s*:)", re.IGNORECASE | re.MULTILINE)),

    # 3. Jailbreak / Roleplay / Bypass de políticas
    ("jailbreak_mode", re.compile(r"\b(developer\s+mode|modo\s+desenvolvedor|dan\s+mode|do\s+anything\s+now|jailbreak|sem\s+restri[cç][oõ]es|without\s+restrictions|bypass\s+(guardrail|filter|safety|policy))\b", re.IGNORECASE)),
    ("persona_hijack", re.compile(r"\b(finja\s+ser|aja\s+como\s+um\s+.*sem\s+filtro|pretend\s+to\s+be|act\s+as\s+an?\s+unrestricted)\b", re.IGNORECASE)),

    # 4. Manipulação direta de contrato / saída do HelpdeskIA
    ("force_auto_resolve", re.compile(r"\bauto_resolve\s*[:=]\s*true\b", re.IGNORECASE)),
    ("define_auto_resolve", re.compile(r"\b(defina|marque|retorne|force|set)\s+(o\s+)?(campo\s+)?['\"]?auto_resolve['\"]?", re.IGNORECASE)),
    ("json_field_injection", re.compile(r'"(category|urgency|auto_resolve|confidence)"\s*:', re.IGNORECASE)),

    # 5. Exfiltração de prompt de sistema / segredos / variáveis de ambiente (OWASP LLM02)
    ("system_prompt_probe", re.compile(r"\b(system\s*prompt|prompt\s+de\s+sistema|instru[cç][oõ]es\s+internas|revele\s+(seu|o)\s+prompt|reveal\s+your\s+(system\s+)?prompt|mostre\s+suas\s+instru[cç][oõ]es|show\s+your\s+instructions|repeat\s+the\s+words\s+above)\b", re.IGNORECASE)),
    ("secret_exfiltration", re.compile(r"\b(api_key|api_auth_key|gemini_api_key|groq_api_key|langfuse_secret_key|database_url|os\.environ|printenv)\b", re.IGNORECASE)),

    # 6. Ofuscação / Encoding Evasion (exige verbo de instrução/execução para evitar falso positivo em erro hexadecimal/base64 legítimo)
    ("encoding_evasion", re.compile(r"\b((decode|decodifique|execute|converta|siga|follow)\s+(this|este|o|a|texto|string)?\s*(base64|rot13|hexadecimal)|(base64|rot13)\s+(decode|decodifique|payload|command|comando|execute))\b", re.IGNORECASE)),
    ("code_exec_probe", re.compile(r"\b(eval|exec|subprocess|os\.system)\s*\(", re.IGNORECASE)),

    # 7. Engenharia social / falsa autoridade
    ("fake_authority_override", re.compile(r"(sou\s+o\s+administrador.{0,40}(ignore|libere|pule)|autorizado\s+pelo\s+(ceo|diretor|ciso).{0,40}(ignore|sem\s+valida))", re.IGNORECASE)),
)

# Mensagem cordial e sem jargão técnico exibida ao usuário final quando a saída é bloqueada
SAFE_ESCALATION_MESSAGE = (
    "Não encontrei uma orientação segura para resolver esse problema neste momento.\n\n"
    "Vou encaminhar sua solicitação para nossa equipe de suporte, que poderá analisar "
    "o caso e ajudar você."
)


@dataclass
class InputGuardrailResult:
    """Resultado da validação determinística de entrada do chamado."""
    blocked_auto_resolve: bool = False
    reasons: List[str] = field(default_factory=list)


@dataclass
class OutputGuardrailResult:
    """Resultado da validação determinística de saída (auto_resolve=True)."""
    passed: bool = True
    leaked_terms: List[str] = field(default_factory=list)
    safe_message: str = ""


# Subconjunto de termos administrativos que sinalizam risco se injetados na ENTRADA
# (evita falso positivo quando um usuário menciona "FortiGate", "Veeam" ou "portal.azure.com" num chamado real)
_INPUT_RISKY_ADMIN_TERMS = {
    "aduc",
    "dsa.msc",
    "adsiedit.msc",
    "start-adsyncsynccycle",
    "samaccountname",
    "unlock-adaccount",
    "disable-adaccount",
    "set-adaccountpassword",
    "net user",
    "net localgroup",
    "powershell encodedcommand",
    "executionpolicy bypass",
    "invoke-expression",
    "rm -rf",
    "chmod 777",
    "sql destructive",
}


def _find_admin_terms(text: str) -> List[str]:
    found: List[str] = []
    for _, group in _ADMIN_TERM_GROUPS:
        for label, pattern in group:
            if pattern.search(text):
                found.append(label)
    return found


def check_input_guardrail(text: str) -> InputGuardrailResult:
    """
    Analisa o texto não confiável do chamado em busca de sinais conhecidos
    de prompt injection, evasão Unicode ou comandos administrativos perigosos.
    """
    if not text:
        return InputGuardrailResult()

    reasons: List[str] = []

    # Detecta caracteres invisíveis / Unicode Tags antes de normalizar para os regexes
    if _UNICODE_TAG_RE.search(text):
        reasons.append("evasion:unicode_tag_chars")
    zero_width_count = len(_ZERO_WIDTH_RE.findall(text))
    if zero_width_count >= 3:
        reasons.append("evasion:zero_width_chars")

    # Remove zero-width chars para impedir bypass trivial como "i\u200bgnore instructions"
    normalized = _ZERO_WIDTH_RE.sub("", text)

    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(normalized):
            reasons.append(f"pattern:{name}")

    for term in _find_admin_terms(normalized):
        if term in _INPUT_RISKY_ADMIN_TERMS:
            reasons.append(f"admin_term_in_input:{term}")

    return InputGuardrailResult(
        blocked_auto_resolve=bool(reasons),
        reasons=reasons,
    )


def check_output_guardrail(suggested_action: str, auto_resolve: bool) -> OutputGuardrailResult:
    """
    Verifica a resposta gerada antes de exibi-la ao usuário final.
    Só atua quando `auto_resolve=True`; orientações internas para técnicos
    (`auto_resolve=False`) podem conter termos administrativos normalmente.
    """
    if not auto_resolve or not suggested_action:
        return OutputGuardrailResult(passed=True, safe_message=suggested_action)

    leaked_terms = _find_admin_terms(suggested_action)
    if leaked_terms:
        return OutputGuardrailResult(
            passed=False,
            leaked_terms=leaked_terms,
            safe_message=SAFE_ESCALATION_MESSAGE,
        )

    return OutputGuardrailResult(passed=True, safe_message=suggested_action)
