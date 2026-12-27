import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { supabase } from '../lib/supabase'
export default function Acompanhar() {
  const { id } = useParams(), [pedido, setPedido] = useState()
  useEffect(() => { supabase.from('pedidos').select('*, itens_do_pedido(*)').eq('id', id).single().then(r => setPedido(r.data)) }, [id])
  return <main><h1>Seu pedido saiu para entrega</h1><p>{pedido?.situacao}</p></main>
}
