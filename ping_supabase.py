import os
from supabase import create_client

# Lee las credenciales de las variables de entorno de GitHub Actions
url = os.environ.get("SUPABASE_URL")
key = os.environ.get("SUPABASE_KEY")

if not url or not key:
    print("❌ Error: Faltan las credenciales de Supabase en el entorno.")
    exit(1)

try:
    print("🔄 Conectando a Supabase para mantener el proyecto activo...")
    supabase = create_client(url, key)
    
    # Realiza una consulta muy liviana (traer 1 solo registro de la tabla insumos)
    response = supabase.table("insumos").select("id").limit(1).execute()
    
    print("✅ ¡Ping exitoso! Supabase se encuentra activo.")
    print(f"Datos recibidos: {response.data}")
except Exception as e:
    print(f"❌ Error al hacer ping a Supabase: {e}")
    exit(1)
