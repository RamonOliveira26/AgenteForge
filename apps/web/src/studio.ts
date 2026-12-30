import type {components} from './schema'
export type Schema=components['schemas']
export async function result<T>(request:Promise<{data?:T;response:Response}>) {
  const {response,data}=await request
  if(!response.ok||!data)throw Error(String(response.status))
  return data
}

export function failure(err:unknown,pt:boolean){
  const code=err instanceof Error?err.message:''
  if(code==='409')return pt?'Conflito de edição. Recarregue a revisão antes de salvar.':'Edit conflict. Reload the revision before saving.'
  if(code==='422')return pt?'Verifique parâmetros, referências e campos obrigatórios.':'Check parameters, references and required fields.'
  if(code==='403')return pt?'Você perdeu acesso a esta operação.':'You no longer have permission.'
  return pt?'Falha ao carregar ou salvar. Tente novamente.':'Unable to load or save. Try again.'
}
