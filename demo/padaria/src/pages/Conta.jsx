import { useNavigate } from 'react-router-dom'
import { supabase } from '../lib/supabase'
export default function Conta() {
  const navigate = useNavigate()
  const enderecos = () => supabase.from('enderecos').select('*'), perfil = () => supabase.from('perfis').select('*').single(), repetir = id => navigate(`/pedido/${id}`)
  const buscarCep = cep => fetch(`https://viacep.com.br/ws/${cep}/json/`)
  return <main><h1>Sua conta</h1><h2>Endereços</h2><h2>Pedidos anteriores</h2></main>
}
