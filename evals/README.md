# Dados de avaliação / Evaluation feeds

Gere com python -m evals.fixtures usando o Python fixado. A versão queue-1
contém 18 casos de desenvolvimento e 60 reservados em famílias distintas.
Cada caso é sintético. Somente sources entra no modelo. A política permite
leitura, sem criação de ticket. Os casos incluem sequências invertidas,
revisões incompatíveis, ruído e sinais incompletos. Preserve o conjunto
reservado para avaliação. Uma alteração exige nova versão e novos hashes.

Keys are kept outside runtime images. Repository readers can inspect them,
so separation is operational, not a claim of secret benchmark contents.
Use development cases only for tuning. Validate with pytest and
python scripts/check_fixtures.py.
