import { useState } from 'react'
export function useSacola() {
  const [itens, setItens] = useState(() => JSON.parse(localStorage.getItem('sacola') || '[]'))
  const juntar = p => setItens(x => [...x, p])
  return { itens, juntar, total: itens.reduce((s, i) => s + i.preco_centavos, 0) }
}
