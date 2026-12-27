import { Link } from 'react-router-dom'
import { preco } from '../lib/preco'
export function CartaoProduto({ produto }) {
  return <Link to={`/produto/${produto.id}`}><img src={produto.foto_url} alt="" /><h3>{produto.nome}</h3><p>{preco(produto.preco_centavos)}</p></Link>
}
