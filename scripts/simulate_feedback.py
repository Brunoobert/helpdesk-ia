"""
Simulação do ciclo completo de feedback humano (E4-04).

Envia alguns chamados para POST /classify e, em seguida, um feedback
(positivo ou negativo) para cada um via POST /feedback. Serve para popular
o PostgreSQL e o dashboard do Langfuse (latência, custo e taxa de acerto).

Uso:
    python scripts/simulate_feedback.py
    python scripts/simulate_feedback.py --base-url http://localhost:8000 --delay 3
"""
import argparse
import os
import time
import uuid

import httpx
from dotenv import load_dotenv

load_dotenv()

# (texto do chamado, feedback do operador: correto?, categoria correta se errado, notas)
CENARIOS = [
    ("Esqueci minha senha de rede e nao consigo logar no Windows.", True, None, "Classificacao perfeita"),
    ("A VPN cai toda vez que tento conectar de casa, erro 809.", True, None, None),
    ("Preciso configurar a VPN no notebook novo do estagiario.", False,
     "INFRAESTRUTURA/VPN/CONFIGURAR", "Era configuracao inicial, nao erro de conexao"),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--delay", type=float, default=3.0, help="Pausa entre chamadas (rate limit do LLM)")
    args = parser.parse_args()

    api_key = os.getenv("API_AUTH_KEY")
    if not api_key:
        raise SystemExit("API_AUTH_KEY nao encontrada no .env")
    headers = {"X-API-Key": api_key}
    run_id = uuid.uuid4().hex[:6]

    with httpx.Client(base_url=args.base_url, headers=headers, timeout=60) as client:
        for i, (texto, correto, categoria_certa, notas) in enumerate(CENARIOS, start=1):
            ticket_id = f"SIM-{run_id}-{i:02d}"

            r = client.post("/classify", json={"ticket_id": ticket_id, "text": texto, "source": "manual"})
            r.raise_for_status()
            res = r.json()
            print(f"[classify] {ticket_id} -> {res['category']} | urg={res['urgency']} "
                  f"| conf={res['confidence']} | {res['processing_ms']}ms")

            payload = {"ticket_id": ticket_id, "correct": correto}
            if categoria_certa:
                payload["correct_category"] = categoria_certa
            if notas:
                payload["notes"] = notas
            fb = client.post("/feedback", json=payload)
            fb.raise_for_status()
            print(f"[feedback] {ticket_id} -> correct={correto} | {fb.json()}")

            time.sleep(args.delay)

    print("\nPronto! Abra http://localhost:3000 -> Dashboard / Traces / Scores.")


if __name__ == "__main__":
    main()
