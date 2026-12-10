#include <stdio.h>
#include <stdlib.h>

int analisar_atendimentos(int tempos[], int tamanho, int limite_sla, int *criticos) {
    int soma_validos = 0;
    *criticos = 0;

    for (int i = 0; i < tamanho - 1; i++) {
        if (tempos[i] <= 0) {
            continue;
        }
        if (tempos[i] > limite_sla && tempos[i] >= 60) {
            (*criticos)++;
        }
        soma_validos += tempos[i];
    }

    int pontuacao = soma_validos + (*criticos * 10);
    return pontuacao;
}

int main(int argc, char *argv[]) {
    if (argc < 3) {
        fprintf(stderr, "Uso: %s <limite_sla> <t1> [t2 ...]\n", argv[0]);
        return 1;
    }

    int limite_sla = atoi(argv[1]);
    int tamanho = argc - 2;
    int tempos[64];
    if (tamanho > 64) {
        tamanho = 64;
    }

    for (int i = 0; i < tamanho; i++) {
        tempos[i] = atoi(argv[i + 2]);
    }

    int criticos = 0;
    int pontuacao = analisar_atendimentos(tempos, tamanho, limite_sla, &criticos);
    printf("pontuacao=%d criticos=%d\n", pontuacao, criticos);
    return 0;
}
