# Ensaio integrado de entrega

Com as ferramentas do [cluster local](cluster.md) e a base do [scanner](supply.md) atualizadas, execute o comando abaixo na raiz do checkout.

```sh
python scripts/af release run --version 1.0.0 --mode rehearsal --integrated-lab
```

O comando rejeita o modo de lançamento real. Cada linha recebe o rótulo de ensaio. O procedimento gera chaves efêmeras, usa um registro local com TLS mútuo e clona o Git local em um repositório descartável sem remoto. Verifica assinatura, imagens e chart antes de instalar nos namespaces isolados de validação e promoção.

O primeiro defeito força a rota de manutenção sem uma versão anterior. O segundo ocorre após a troca de tráfego. A reversão restaura a versão azul, que conclui a tarefa pendente. Como o defeito foi injetado reduzindo o número de réplicas, a nova tentativa restaura somente as réplicas verdes. O ensaio confere os digests de novo, exige que o consumidor verde esteja parado até a troca e verifica por TLS o resultado da mesma tarefa. Uma falha real no código exigiria uma versão corrigida e outra validação.

## Resultado local de 01/01/2027

O ensaio interrompeu o controlador após a segunda promoção e após a criação da tag anotada no clone descartável. Cada retomada leu o destino antes de decidir se precisava agir. O teste confirmou a versão verde ativa, o consumidor azul parado, uma única tarefa e a referência Git esperada. Conferiu também que a árvore de trabalho, o HEAD, os remotos e as tags do projeto permaneceram iguais.

O recibo local em `.agentforge/evidence/096/lifecycle.json` vincula o manifesto ao identificador das imagens de ensaio. A aprovação, a publicação externa e as janelas de observação são simuladas. O resultado `REHEARSAL_PASSED` não habilita produção. Os [critérios reais](release.md) continuam pendentes, inclusive a [qualidade do modelo](../project/qualification.md).
