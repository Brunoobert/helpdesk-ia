"""
Executor real do Plano de Teste de Mutantes em C (Linguagem C + ziglang cc).

Fluxo:
1. Lê o código original `mutacao_c/analisa_chamados.c`.
2. Gera os 8 arquivos-fonte mutantes em `mutacao_c/mutantes/` aplicando os operadores
   descritos em `operadores_mutacao.pdf`.
3. Compila o original e os 8 mutantes via `python -m ziglang cc`.
4. Executa a Rodada 1 (Entrada E1) primeiro no Original e depois nos 8 mutantes.
5. Para os mutantes que sobreviverem à E1, executa a Rodada 2 (Entradas E2 / E3),
   sempre rodando primeiro no Original e depois no mutante sobrevivente.
6. Grava toda a evidência real de execução em `docs/resultados_mutacao_c.json`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ORIGINAL_C = ROOT / "mutacao_c" / "analisa_chamados.c"
MUTANTS_DIR = ROOT / "mutacao_c" / "mutantes"
BIN_DIR = ROOT / "mutacao_c" / "bin"
CACHE_DIR = ROOT / "mutacao_c" / ".zig-cache"
RESULTS_JSON = ROOT / "docs" / "resultados_mutacao_c.json"
TIMEOUT_SEC = 2.0


@dataclass(frozen=True)
class MutantSpec:
    mut_id: str
    filename: str
    categoria_pdf: str
    operador: str
    linha: int
    original_line: str
    mutated_line: str
    impacto_esperado: str


MUTANTS: list[MutantSpec] = [
    MutantSpec(
        mut_id="M1",
        filename="m1_relacional.c",
        categoria_pdf="2. Mutação Relacional",
        operador=">= substituído por >",
        linha=12,
        original_line="        if (tempos[i] > limite_sla && tempos[i] >= 60) {",
        mutated_line="        if (tempos[i] > limite_sla && tempos[i] > 60) {",
        impacto_esperado="Chamado com tempo exatamente igual a 60 deixa de ser contado como crítico.",
    ),
    MutantSpec(
        mut_id="M2",
        filename="m2_logica.c",
        categoria_pdf="3. Mutação Lógica",
        operador="&& substituído por ||",
        linha=12,
        original_line="        if (tempos[i] > limite_sla && tempos[i] >= 60) {",
        mutated_line="        if (tempos[i] > limite_sla || tempos[i] >= 60) {",
        impacto_esperado="Chamado acima de limite_sla, mas menor que 60, é contado indevidamente como crítico.",
    ),
    MutantSpec(
        mut_id="M3",
        filename="m3_atribuicao.c",
        categoria_pdf="5. Mutação de Atribuição",
        operador="+= substituído por -=",
        linha=15,
        original_line="        soma_validos += tempos[i];",
        mutated_line="        soma_validos -= tempos[i];",
        impacto_esperado="Soma dos tempos válidos torna-se negativa (subtrai em vez de somar).",
    ),
    MutantSpec(
        mut_id="M4",
        filename="m4_aritmetica.c",
        categoria_pdf="1. Mutação Aritmética",
        operador="+ substituído por -",
        linha=18,
        original_line="    int pontuacao = soma_validos + (*criticos * 10);",
        mutated_line="    int pontuacao = soma_validos - (*criticos * 10);",
        impacto_esperado="Penalidade dos críticos é subtraída em vez de somada à pontuação final.",
    ),
    MutantSpec(
        mut_id="M5",
        filename="m5_controle_fluxo.c",
        categoria_pdf="9. Mutação de Controle de Fluxo",
        operador="continue substituído por break",
        linha=10,
        original_line="            continue;",
        mutated_line="            break;",
        impacto_esperado="Interrompe o laço ao encontrar tempo <= 0, ignorando chamados posteriores.",
    ),
    MutantSpec(
        mut_id="M6",
        filename="m6_incremento.c",
        categoria_pdf="4. Mutação de Incremento/Decremento",
        operador="i++ substituído por i--",
        linha=8,
        original_line="    for (int i = 0; i < tamanho; i++) {",
        mutated_line="    for (int i = 0; i < tamanho; i--) {",
        impacto_esperado="Controle do laço decrementa i, causando loop infinito ou falha de acesso à memória.",
    ),
    MutantSpec(
        mut_id="M7",
        filename="m7_condicional.c",
        categoria_pdf="6. Mutação Condicional",
        operador="Constante 0 alterada para 15",
        linha=9,
        original_line="        if (tempos[i] <= 0) {",
        mutated_line="        if (tempos[i] <= 15) {",
        impacto_esperado="Chamados válidos entre 1 e 15 minutos passam a ser ignorados.",
    ),
    MutantSpec(
        mut_id="M8",
        filename="m8_loop.c",
        categoria_pdf="8. Mutação de Loop",
        operador="Condição de parada i < tamanho alterada para i < tamanho - 1",
        linha=8,
        original_line="    for (int i = 0; i < tamanho; i++) {",
        mutated_line="    for (int i = 0; i < tamanho - 1; i++) {",
        impacto_esperado="Último chamado do vetor deixa de ser processado no laço.",
    ),
]


def compile_c(src: Path, out_exe: Path) -> None:
    import os

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["ZIG_GLOBAL_CACHE_DIR"] = str(CACHE_DIR)
    env["ZIG_LOCAL_CACHE_DIR"] = str(CACHE_DIR)
    cmd = [
        sys.executable, "-m", "ziglang", "cc", "-O0", "-w",
        str(src), "-o", str(out_exe),
    ]
    proc = subprocess.run(cmd, cwd=str(BIN_DIR), capture_output=True, text=True, env=env, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Falha ao compilar {src}: {proc.stderr or proc.stdout}")


def run_binary(exe: Path, args: list[str]) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SEC,
            check=False,
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        return {
            "returncode": proc.returncode,
            "timeout": False,
            "elapsed_ms": elapsed_ms,
            "stdout": stdout,
            "stderr": stderr,
            "saida_resumo": stdout if proc.returncode == 0 else f"Erro execução (exit={proc.returncode})",
        }
    except subprocess.TimeoutExpired:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        return {
            "returncode": None,
            "timeout": True,
            "elapsed_ms": elapsed_ms,
            "stdout": "",
            "stderr": f"Timeout > {TIMEOUT_SEC}s",
            "saida_resumo": f"Timeout (> {TIMEOUT_SEC:.0f}s — loop infinito)",
        }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--compile-only", action="store_true")
    parser.add_argument("--run-only", action="store_true")
    args = parser.parse_args()

    run_all = not (args.generate_only or args.compile_only or args.run_only)

    source_text = ORIGINAL_C.read_text(encoding="utf-8")
    source_lines = source_text.splitlines()

    MUTANTS_DIR.mkdir(parents=True, exist_ok=True)
    BIN_DIR.mkdir(parents=True, exist_ok=True)

    original_exe = BIN_DIR / "original.exe"
    mutant_exes: dict[str, Path] = {m.mut_id: BIN_DIR / f"{m.mut_id.lower()}.exe" for m in MUTANTS}

    if run_all or args.generate_only:
        for m in MUTANTS:
            lines = list(source_lines)
            idx = m.linha - 1
            if lines[idx] != m.original_line:
                raise AssertionError(
                    f"{m.mut_id}: linha {m.linha} esperada '{m.original_line}', encontrada '{lines[idx]}'"
                )
            lines[idx] = m.mutated_line
            mut_src = MUTANTS_DIR / m.filename
            mut_src.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if args.generate_only:
        print(f"Gerados {len(MUTANTS)} arquivos mutantes em {MUTANTS_DIR}")
        return

    if run_all or args.compile_only:
        compile_c(ORIGINAL_C, original_exe)
        for m in MUTANTS:
            compile_c(MUTANTS_DIR / m.filename, mutant_exes[m.mut_id])

    if args.compile_only:
        print(f"Compilados original + {len(MUTANTS)} mutantes em {BIN_DIR}")
        return

    # Definição das entradas de teste
    inputs = {
        "E1": {
            "id": "E1",
            "descricao": "limite_sla=30, tempos=[10, 20, 70, 0, 80]",
            "args": ["30", "10", "20", "70", "0", "80"],
        },
        "E2": {
            "id": "E2",
            "descricao": "limite_sla=30, tempos=[10, 60] (valor limite exato 60)",
            "args": ["30", "10", "60"],
        },
        "E3": {
            "id": "E3",
            "descricao": "limite_sla=30, tempos=[45] (valor intermediário 30 < 45 < 60)",
            "args": ["30", "45"],
        },
    }

    # Rodada 1: Executar E1 inicialmente no Original e depois nos 8 mutantes
    orig_e1 = run_binary(original_exe, inputs["E1"]["args"])
    round1: list[dict[str, Any]] = []
    survivors: list[MutantSpec] = []

    for m in MUTANTS:
        res_m = run_binary(mutant_exes[m.mut_id], inputs["E1"]["args"])
        killed = (
            res_m["timeout"]
            or res_m["returncode"] != orig_e1["returncode"]
            or res_m["stdout"] != orig_e1["stdout"]
        )
        status = "MORTO" if killed else "VIVO"
        if not killed:
            survivors.append(m)
        round1.append({
            "mut_id": m.mut_id,
            "entrada_id": "E1",
            "entrada": inputs["E1"]["descricao"],
            "saida_original": orig_e1["saida_resumo"],
            "saida_mutante": res_m["saida_resumo"],
            "status": status,
        })

    # Rodada 2: Para cada mutante sobrevivente, trocar entrada (Original primeiro, depois Mutante)
    retest_map = {"M1": "E2", "M2": "E3"}
    round2: list[dict[str, Any]] = []
    final_killed = {r["mut_id"]: (r["status"] == "MORTO") for r in round1}

    for m in survivors:
        inp_id = retest_map[m.mut_id]
        inp = inputs[inp_id]
        orig_res = run_binary(original_exe, inp["args"])
        mut_res = run_binary(mutant_exes[m.mut_id], inp["args"])
        killed = (
            mut_res["timeout"]
            or mut_res["returncode"] != orig_res["returncode"]
            or mut_res["stdout"] != orig_res["stdout"]
        )
        status = "MORTO" if killed else "VIVO"
        if killed:
            final_killed[m.mut_id] = True
        round2.append({
            "mut_id": m.mut_id,
            "entrada_id": inp_id,
            "entrada": inp["descricao"],
            "saida_original": orig_res["saida_resumo"],
            "saida_mutante": mut_res["saida_resumo"],
            "status": status,
        })

    total_muts = len(MUTANTS)
    mortos_r1 = sum(1 for r in round1 if r["status"] == "MORTO")
    mortos_total = sum(1 for v in final_killed.values() if v)

    payload = {
        "programa_original": str(ORIGINAL_C.relative_to(ROOT)),
        "compilador": "ziglang cc (zig 0.17.1)",
        "entradas": inputs,
        "mutantes": [
            {
                "id": m.mut_id,
                "arquivo": m.filename,
                "categoria": m.categoria_pdf,
                "operador": m.operador,
                "linha": m.linha,
                "codigo_original": m.original_line.strip(),
                "codigo_mutado": m.mutated_line.strip(),
                "impacto_esperado": m.impacto_esperado,
            }
            for m in MUTANTS
        ],
        "rodada_1": round1,
        "rodada_2": round2,
        "resumo": {
            "total_mutantes": total_muts,
            "mortos_rodada_1": mortos_r1,
            "vivos_rodada_1": total_muts - mortos_r1,
            "escore_rodada_1_pct": round(mortos_r1 / total_muts * 100, 1),
            "mortos_final": mortos_total,
            "vivos_final": total_muts - mortos_total,
            "escore_final_pct": round(mortos_total / total_muts * 100, 1),
        },
    }

    RESULTS_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["resumo"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
