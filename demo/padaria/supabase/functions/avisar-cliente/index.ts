import { Resend } from 'npm:resend'
import { createClient } from 'npm:@supabase/supabase-js'
const resend = new Resend(Deno.env.get('RESEND_API_KEY'))
Deno.serve(async req => { const db = createClient(Deno.env.get('SUPABASE_URL'), Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')); await db.from('perfis').select('email'); await resend.emails.send({}); return new Response('ok') })
