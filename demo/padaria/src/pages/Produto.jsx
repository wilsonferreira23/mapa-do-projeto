import { useNavigate, useParams } from 'react-router-dom'
import { supabase } from '../lib/supabase'
import { useSacola } from '../hooks/useSacola'
import { BotaoPrincipal } from '../components/BotaoPrincipal'
export default function Produto() {
  const { id } = useParams(), { juntar } = useSacola(), navigate = useNavigate()
  const comprar = async () => { const { data } = await supabase.from('produtos').select('*').eq('id', id).single(); juntar(data); navigate('/sacola') }
  return <main><h1>Pão de fermentação natural</h1><button className="discreto" onClick={comprar}>Pôr na sacola</button></main>
}
