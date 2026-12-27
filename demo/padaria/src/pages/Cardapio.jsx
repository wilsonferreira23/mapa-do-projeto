import { useEffect, useState } from 'react'
import { supabase } from '../lib/supabase'
import { CartaoProduto } from '../components/CartaoProduto'
export default function Cardapio() {
  const [produtos, setProdutos] = useState([])
  useEffect(() => { supabase.from('produtos').select('*').eq('disponivel', true).then(r => setProdutos(r.data)) }, [])
  return <main><h1>Saiu do forno</h1>{produtos.map(p => <CartaoProduto key={p.id} produto={p} />)}</main>
}
