import Stripe from 'npm:stripe'
import { createClient } from 'npm:@supabase/supabase-js'
const stripe = new Stripe(Deno.env.get('STRIPE_SECRET_KEY'))
Deno.serve(async req => { const db = createClient(Deno.env.get('SUPABASE_URL'), Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')); const { data } = await db.from('pedidos').insert({}).select().single(); await db.from('itens_do_pedido').insert([]); await stripe.paymentIntents.create({}); return Response.json({ pedido_id: data.id }) })
