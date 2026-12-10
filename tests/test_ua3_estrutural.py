"""
Plano de Teste Estrutural (Caixa-Branca — Fluxo de Dados) — Disciplina: Teste de Software (UA3)
Função sob teste: `app.rag.chunk_document` (app/rag.py, linhas 59-89).

Critérios estruturais avaliados:
- Todos-Nós (9 nós no GFC)
- Todas-Arestas (11 arestas no GFC; Complexidade Ciclomática V(G) = 4)
- Todas-Definições (all-defs)
- Todos-Usos (all-uses: 21 associações def-uso entre nós, sendo 15 c-uso e 6 p-uso)

A captura do caminho percorrido é feita em tempo real com `sys.settrace` sobre a execução
real de `chunk_document`, sem alterar o código de produção, gravando `docs/resultados_ua3.json`.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.rag import chunk_document

RESULTS_PATH = Path(__file__).resolve().parent.parent / "docs" / "resultados_ua3.json"

# Mapeamento exato das linhas de app/rag.py para os 9 nós do GFC de chunk_document
LINE_TO_NODE: dict[int, int] = {
    59: 1,
    65: 1,
    67: 2,
    68: 3,
    69: 3,
    70: 3,
    72: 3,
    73: 3,
    75: 4,
    76: 5,
    77: 5,
    78: 5,
    79: 5,
    81: 6,
    82: 6,
    83: 7,
    84: 8,
    85: 8,
    86: 8,
    87: 8,
    89: 9,
}

ALL_NODES = [1, 2, 3, 4, 5, 6, 7, 8, 9]
ALL_EDGES = [
    (1, 2),
    (2, 3),
    (2, 6),
    (3, 4),
    (4, 5),
    (5, 4),
    (4, 9),
    (6, 7),
    (7, 8),
    (8, 7),
    (7, 9),
]

# Conjunto completo de elementos requeridos (21 associações def-uso inter-nós)
# Formato: id, tipo ("c-uso" | "p-uso"), associacao (notação formal), variavel, requisito
ALL_DEF_USE_ASSOCIATIONS: list[dict[str, Any]] = [
    {"id": "DU1",  "tipo": "c-uso", "assoc": "(1, 3, text)",               "variavel": "text",          "def_node": 1, "use": 3},
    {"id": "DU2",  "tipo": "c-uso", "assoc": "(1, 6, text)",               "variavel": "text",          "def_node": 1, "use": 6},
    {"id": "DU3",  "tipo": "p-uso", "assoc": "(1, (2, 3), is_markdown)",   "variavel": "is_markdown",   "def_node": 1, "use": (2, 3)},
    {"id": "DU4",  "tipo": "p-uso", "assoc": "(1, (2, 6), is_markdown)",   "variavel": "is_markdown",   "def_node": 1, "use": (2, 6)},
    {"id": "DU5",  "tipo": "c-uso", "assoc": "(1, 3, chunk_size)",         "variavel": "chunk_size",    "def_node": 1, "use": 3},
    {"id": "DU6",  "tipo": "c-uso", "assoc": "(1, 6, chunk_size)",         "variavel": "chunk_size",    "def_node": 1, "use": 6},
    {"id": "DU7",  "tipo": "c-uso", "assoc": "(1, 3, overlap)",            "variavel": "overlap",       "def_node": 1, "use": 3},
    {"id": "DU8",  "tipo": "c-uso", "assoc": "(1, 6, overlap)",            "variavel": "overlap",       "def_node": 1, "use": 6},
    {"id": "DU9",  "tipo": "c-uso", "assoc": "(1, 5, result)",             "variavel": "result",        "def_node": 1, "use": 5},
    {"id": "DU10", "tipo": "c-uso", "assoc": "(1, 8, result)",             "variavel": "result",        "def_node": 1, "use": 8},
    {"id": "DU11", "tipo": "c-uso", "assoc": "(1, 9, result)",             "variavel": "result",        "def_node": 1, "use": 9},
    {"id": "DU12", "tipo": "c-uso", "assoc": "(5, 5, result)",             "variavel": "result",        "def_node": 5, "use": 5},
    {"id": "DU13", "tipo": "c-uso", "assoc": "(5, 9, result)",             "variavel": "result",        "def_node": 5, "use": 9},
    {"id": "DU14", "tipo": "c-uso", "assoc": "(8, 8, result)",             "variavel": "result",        "def_node": 8, "use": 8},
    {"id": "DU15", "tipo": "c-uso", "assoc": "(8, 9, result)",             "variavel": "result",        "def_node": 8, "use": 9},
    {"id": "DU16", "tipo": "p-uso", "assoc": "(3, (4, 5), chunks_finais)", "variavel": "chunks_finais", "def_node": 3, "use": (4, 5)},
    {"id": "DU17", "tipo": "p-uso", "assoc": "(3, (4, 9), chunks_finais)", "variavel": "chunks_finais", "def_node": 3, "use": (4, 9)},
    {"id": "DU18", "tipo": "p-uso", "assoc": "(6, (7, 8), str_chunks)",    "variavel": "str_chunks",    "def_node": 6, "use": (7, 8)},
    {"id": "DU19", "tipo": "p-uso", "assoc": "(6, (7, 9), str_chunks)",    "variavel": "str_chunks",    "def_node": 6, "use": (7, 9)},
    {"id": "DU20", "tipo": "c-uso", "assoc": "(4, 5, chunk)",              "variavel": "chunk",         "def_node": 4, "use": 5},
    {"id": "DU21", "tipo": "c-uso", "assoc": "(7, 8, chunk)",              "variavel": "chunk",         "def_node": 7, "use": 8},
]

# Nós onde cada variável é redefinida (para checagem de caminho livre de definição)
VAR_DEF_NODES: dict[str, set[int]] = {
    "text": {1},
    "is_markdown": {1},
    "chunk_size": {1},
    "overlap": {1},
    "result": {1, 5, 8},
    "chunks_finais": {3},
    "str_chunks": {6},
    "chunk": {4, 7},
}


def trace_chunk_document(text: str, is_markdown: bool, chunk_size: int, overlap: int) -> tuple[list[dict[str, Any]], list[int]]:
    """Executa chunk_document real com sys.settrace e retorna (resultado, sequencia_de_nos)."""
    nodes_seq: list[int] = [1]  # Nó 1 = entrada da função (parâmetros + result = [])
    target_code = chunk_document.__code__

    def _tracer(frame, event, arg):
        if frame.f_code is target_code and event == "line":
            node = LINE_TO_NODE.get(frame.f_lineno)
            if node is not None and (not nodes_seq or nodes_seq[-1] != node):
                nodes_seq.append(node)
        return _tracer

    prev_trace = sys.gettrace()
    sys.settrace(_tracer)
    try:
        output = chunk_document(
            text=text,
            is_markdown=is_markdown,
            chunk_size=chunk_size,
            overlap=overlap,
        )
    finally:
        sys.settrace(prev_trace)

    return output, nodes_seq


def associations_covered_by_path(path: list[int]) -> list[str]:
    """Verifica quais associações def-uso (com caminho livre de definição) são exercitadas pelo caminho."""
    covered: list[str] = []
    for assoc in ALL_DEF_USE_ASSOCIATIONS:
        var = assoc["variavel"]
        d = assoc["def_node"]
        u = assoc["use"]
        defs = VAR_DEF_NODES[var]

        matched = False
        for i, node in enumerate(path):
            if node != d:
                continue
            # Procura o uso após a definição em i sem redefinição intermediária
            if isinstance(u, int):
                for j in range(i + 1, len(path)):
                    if path[j] == u:
                        matched = True
                        break
                    if path[j] in defs:
                        break
            else:
                u_from, u_to = u
                for j in range(i + 1, len(path) - 1):
                    if path[j] == u_from and path[j + 1] == u_to:
                        matched = True
                        break
                    if path[j] in defs:
                        break
            if matched:
                break

        if matched:
            covered.append(assoc["id"])
    return covered


@dataclass(frozen=True)
class StructuralCase:
    ct_id: str
    elemento_requerido: str
    entrada_resumo: str
    text: str
    is_markdown: bool
    chunk_size: int
    overlap: int
    esperado_resumo: str
    expected_len: int
    expected_has_metadata: bool


CASES: list[StructuralCase] = [
    StructuralCase(
        ct_id="CT1",
        elemento_requerido="(1, (2, 6), is_markdown); (1, 6, text/chunk_size/overlap); (6, (7, 9), str_chunks); (1, 9, result)",
        entrada_resumo='text="", is_markdown=False, chunk_size=100, overlap=20',
        text="",
        is_markdown=False,
        chunk_size=100,
        overlap=20,
        esperado_resumo="Lista vazia [] (0 chunks; laço 2 não executa)",
        expected_len=0,
        expected_has_metadata=False,
    ),
    StructuralCase(
        ct_id="CT2",
        elemento_requerido="(6, (7, 8), str_chunks); (7, 8, chunk); (1, 8, result); (8, 9, result)",
        entrada_resumo='text="VPN fora do ar.", is_markdown=False, chunk_size=100, overlap=20',
        text="VPN fora do ar.",
        is_markdown=False,
        chunk_size=100,
        overlap=20,
        esperado_resumo="1 chunk com metadata={} (laço 2 executa 1 vez)",
        expected_len=1,
        expected_has_metadata=False,
    ),
    StructuralCase(
        ct_id="CT3",
        elemento_requerido="(8, 8, result) [redefinição→uso entre iterações do laço 2]",
        entrada_resumo='text="A"*220, is_markdown=False, chunk_size=100, overlap=20',
        text="A" * 220,
        is_markdown=False,
        chunk_size=100,
        overlap=20,
        esperado_resumo="3 chunks com metadata={} (laço 2 executa 3 vezes)",
        expected_len=3,
        expected_has_metadata=False,
    ),
    StructuralCase(
        ct_id="CT4",
        elemento_requerido="(1, (2, 3), is_markdown); (1, 3, text/chunk_size/overlap); (3, (4, 9), chunks_finais); (1, 9, result)",
        entrada_resumo='text="", is_markdown=True, chunk_size=100, overlap=20',
        text="",
        is_markdown=True,
        chunk_size=100,
        overlap=20,
        esperado_resumo="Lista vazia [] (0 chunks; laço 1 não executa)",
        expected_len=0,
        expected_has_metadata=False,
    ),
    StructuralCase(
        ct_id="CT5",
        elemento_requerido="(3, (4, 5), chunks_finais); (4, 5, chunk); (1, 5, result); (5, 9, result)",
        entrada_resumo='text="## VPN\\nReiniciar cliente VPN.", is_markdown=True, chunk_size=200, overlap=20',
        text="## VPN\nReiniciar cliente VPN.",
        is_markdown=True,
        chunk_size=200,
        overlap=20,
        esperado_resumo='1 chunk com metadata={"secao": "VPN"} (laço 1 executa 1 vez)',
        expected_len=1,
        expected_has_metadata=True,
    ),
    StructuralCase(
        ct_id="CT6",
        elemento_requerido="(5, 5, result) [redefinição→uso entre iterações do laço 1]",
        entrada_resumo='text="## VPN\\nErro 809.\\n## AD\\nReset senha.", is_markdown=True, chunk_size=100, overlap=20',
        text="## VPN\nErro 809.\n## AD\nReset senha.",
        is_markdown=True,
        chunk_size=100,
        overlap=20,
        esperado_resumo='2 chunks com metadata de seção ("VPN" e "AD") (laço 1 executa 2 vezes)',
        expected_len=2,
        expected_has_metadata=True,
    ),
]

_CAPTURED_CASES: list[dict[str, Any]] = []


@pytest.fixture(scope="module", autouse=True)
def persist_ua3_results():
    _CAPTURED_CASES.clear()
    yield

    nodes_hit: set[int] = set()
    edges_hit: set[tuple[int, int]] = set()
    du_hit: set[str] = set()

    for rec in _CAPTURED_CASES:
        path = rec["caminho_nos"]
        nodes_hit.update(path)
        for a, b in zip(path, path[1:]):
            edges_hit.add((a, b))
        du_hit.update(rec["associacoes_cobertas"])

    # Todas-Definições: para cada (def_node, variavel) em ALL_DEF_USE_ASSOCIATIONS, pelo menos 1 uso coberto
    all_defs_pairs = sorted({(a["def_node"], a["variavel"]) for a in ALL_DEF_USE_ASSOCIATIONS})
    defs_covered = set()
    for a in ALL_DEF_USE_ASSOCIATIONS:
        if a["id"] in du_hit:
            defs_covered.add((a["def_node"], a["variavel"]))

    summary = {
        "total_cts": len(_CAPTURED_CASES),
        "ok": sum(1 for r in _CAPTURED_CASES if r["status"] == "OK"),
        "erro": sum(1 for r in _CAPTURED_CASES if r["status"] == "ERRO"),
        "cobertura": {
            "todos_nos": {
                "cobertos": len(nodes_hit),
                "total": len(ALL_NODES),
                "percentual": round(len(nodes_hit) / len(ALL_NODES) * 100, 1),
            },
            "todas_arestas": {
                "cobertos": len(edges_hit),
                "total": len(ALL_EDGES),
                "percentual": round(len(edges_hit) / len(ALL_EDGES) * 100, 1),
            },
            "todas_definicoes": {
                "cobertos": len(defs_covered),
                "total": len(all_defs_pairs),
                "percentual": round(len(defs_covered) / len(all_defs_pairs) * 100, 1),
            },
            "todos_usos": {
                "cobertos": len(du_hit),
                "total": len(ALL_DEF_USE_ASSOCIATIONS),
                "percentual": round(len(du_hit) / len(ALL_DEF_USE_ASSOCIATIONS) * 100, 1),
            },
        },
        "elementos_requeridos": ALL_DEF_USE_ASSOCIATIONS,
        "casos_de_teste": _CAPTURED_CASES,
    }

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)


@pytest.mark.parametrize("case", CASES, ids=[c.ct_id for c in CASES])
def test_ua3_estrutural(case: StructuralCase):
    output, path = trace_chunk_document(
        text=case.text,
        is_markdown=case.is_markdown,
        chunk_size=case.chunk_size,
        overlap=case.overlap,
    )

    covered_dus = associations_covered_by_path(path)
    has_meta = bool(output and output[0].get("metadata"))
    passed = (len(output) == case.expected_len) and (has_meta == case.expected_has_metadata)

    if len(output) == 0:
        obtido_resumo = "[] (0 chunks)"
    else:
        metas = [item["metadata"] for item in output]
        obtido_resumo = f"{len(output)} chunk(s); metadata={metas}"

    _CAPTURED_CASES.append(
        {
            "id": case.ct_id,
            "elemento_requerido": case.elemento_requerido,
            "entrada": case.entrada_resumo,
            "esperado": case.esperado_resumo,
            "caminho_nos": path,
            "caminho_str": " → ".join(str(n) for n in path),
            "resultado_ocorrido": obtido_resumo,
            "associacoes_cobertas": covered_dus,
            "status": "OK" if passed else "ERRO",
        }
    )

    assert len(output) == case.expected_len, f"{case.ct_id}: esperado {case.expected_len} chunks, obtido {len(output)}"
    assert has_meta == case.expected_has_metadata, f"{case.ct_id}: metadata divergente ({output})"
