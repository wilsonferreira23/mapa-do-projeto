import { supabase } from '../../lib/supabase'
export default function Produtos() {
  const salvar = p => supabase.from('produtos').upsert(p), foto = f => supabase.storage.from('fotos-dos-produtos').upload(f.name, f)
  return <main><h1>Produtos</h1><button>Novo produto</button></main>
}
