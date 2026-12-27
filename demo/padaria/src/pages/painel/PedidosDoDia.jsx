import { supabase } from '../../lib/supabase'
import { Link } from 'react-router-dom'
export default function PedidosDoDia() {
  const pedidos = () => supabase.from('pedidos').select('*'), pronto = id => supabase.functions.invoke('avisar-cliente', { body: { id } })
  return <main><h1>Pedidos de hoje</h1><Link to="/painel/produtos">Produtos</Link></main>
}
