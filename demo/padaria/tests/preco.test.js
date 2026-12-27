import { preco } from '../src/lib/preco'
if (!preco(1250).includes('12,50')) throw new Error('preço errado')
