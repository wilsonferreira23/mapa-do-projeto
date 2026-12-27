import { BrowserRouter, Routes, Route } from 'react-router-dom'
import Inicio from './pages/Inicio'
import Cardapio from './pages/Cardapio'
import Produto from './pages/Produto'
import Sacola from './pages/Sacola'
import Pagamento from './pages/Pagamento'
import Acompanhar from './pages/Acompanhar'
import Conta from './pages/Conta'
import PedidosDoDia from './pages/painel/PedidosDoDia'
import Produtos from './pages/painel/Produtos'
export default function App() {
  return <BrowserRouter><Routes>
    <Route path="/" element={<Inicio />} />
    <Route path="/cardapio" element={<Cardapio />} />
    <Route path="/produto/:id" element={<Produto />} />
    <Route path="/sacola" element={<Sacola />} />
    <Route path="/pagamento" element={<Pagamento />} />
    <Route path="/pedido/:id" element={<Acompanhar />} />
    <Route path="/conta" element={<Conta />} />
    <Route path="/painel" element={<PedidosDoDia />} />
    <Route path="/painel/produtos" element={<Produtos />} />
  </Routes></BrowserRouter>
}
