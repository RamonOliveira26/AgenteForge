# Demonstração de cinco minutos / Five-minute walkthrough

Execute `make demo-incident` para iniciar um ambiente efêmero com Keycloak,
dados sintéticos e duas sessões independentes. A publicação usa uma terceira
conta administrativa. Para validar recusas e retomada use também
`python scripts/check_approval.py`.

1. No primeiro minuto, publique a configuração versionada e repita a operação.
   Mostre que o identificador permanece o mesmo.
2. Como operador, inicie INC-001 e compare a implantação, o erro e a fila.
   Aponte a evidência de CPU que não confirma a hipótese.
3. Como aprovador, examine o resumo e autorize o ticket local. Mostre a
   execução filha do simulador e os valores de uso estimado.
4. Mostre a abstenção em INC-002 e negue o ticket para INC-003.
5. Exporte o Markdown, confira o histórico e mostre a recuperação após reinício.

No external credentials are required. The lab creates only local synthetic
tickets. The model sees scoped data and no test expectations. Exported
reports contain selected source identifiers and no authentication material.
