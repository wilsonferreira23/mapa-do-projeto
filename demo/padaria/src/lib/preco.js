export const preco = centavos => (centavos / 100).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
