import Stripe from 'npm:stripe'
import { createClient } from 'npm:@supabase/supabase-js'
Deno.serve(async req => { const db = createClient(Deno.env.get('SUPABASE_URL'), Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')); await db.from('pedidos').update({ situacao: 'pago' }); return new Response('ok') })
