import logging
import os
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from supabase import create_client, Client
from dotenv import load_dotenv
from openai import OpenAI

# Configure logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# -----------------------------
# Exemple en Python (backend) : réponses basées sur les actions
# -----------------------------
ACTION_RESPONSES = {
    "Biked to class": "Super que tu utilises ton vélo ! Tu pourrais aussi réduire ton temps de douche pour économiser encore plus de ressources.",
    "Recycled plastic": "Bravo pour le recyclage ! Essaie d’acheter des produits avec moins d’emballage pour réduire encore plus tes déchets.",
    "Used reusable bottle": "Bien joué avec ta gourde réutilisable ! Tu pourrais aussi apporter tes propres couverts quand tu manges dehors.",
    "Plant-based meal": "Top tes repas végétaux ! Tu pourrais cultiver des herbes aromatiques chez toi pour réduire ton empreinte carbone.",
    "Saved electricity": "Tu économises de l’électricité ! Pense aussi à débrancher les appareils quand tu ne les utilises pas.",
    "Reusable shopping bag": "Bravo pour les sacs réutilisables ! Essaie de privilégier les marchés locaux pour réduire les kilomètres alimentaires.",
}

def get_tip_for_action(action: str) -> str:
    return ACTION_RESPONSES.get(action, "Continue tes efforts ! Chaque petit geste compte pour la planète.")

# -----------------------------
# Load environment variables
# -----------------------------
load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise Exception("Missing Supabase credentials")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

app = FastAPI()

# ✅ Enable CORS for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001", "https://3ce3-70-126-30-23.ngrok-free.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -----------------------------
# MODELS
# -----------------------------
class ScoreInput(BaseModel):
    user_id: str
    points: int

class ActionInput(BaseModel):
    user_id: str
    name: str
    points: int
    category: str
    description: str
    impact: str
    carbon_saved: float = 0
    water_saved: float = 0
    waste_saved: float = 0
    energy_saved: float = 0

class ChatRequest(BaseModel):
    message: str
    user_id: Optional[str] = None

# -----------------------------
# ENDPOINTS
# -----------------------------
@app.get("/ping")
async def ping():
    logger.info("Ping endpoint called")
    return {"status": "alive"}

@app.post("/initialize-score")
def initialize_score(data: ScoreInput):
    try:
        logger.info(f"Initializing score for user {data.user_id} with {data.points} points")
        response = supabase.table("profiles").update({"points": data.points}).eq("id", data.user_id).execute()
        if len(response.data) == 0:
            raise HTTPException(status_code=404, detail="User not found")
        return {"message": f"Points initialized to {data.points}", "data": response.data}
    except Exception as e:
        logger.error(f"Error in /initialize-score: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/add-score")
def add_score(data: ScoreInput):
    try:
        result = supabase.table("profiles").select("points").eq("id", data.user_id).execute()
        if not result.data:
            raise HTTPException(status_code=404, detail="User not found")

        current = result.data[0].get("points", 0)
        new_total = current + data.points
        update = supabase.table("profiles").update({"points": new_total}).eq("id", data.user_id).execute()

        return {"message": f"Added {data.points} points", "old_points": current, "new_points": new_total, "data": update.data}
    except Exception as e:
        logger.error(f"Error in /add-score: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/get-score")
def get_score(user_id: str = Query(..., description="User UUID")):
    try:
        response = supabase.table("profiles").select("points").eq("id", user_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="User not found")
        return {"user_id": user_id, "points": response.data[0]["points"]}
    except Exception as e:
        logger.error(f"Error in /get-score: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/log-action")
def log_action(data: ActionInput):
    try:
        user_check = supabase.table("profiles").select("id, points").eq("id", data.user_id).execute()
        if not user_check.data:
            raise HTTPException(status_code=404, detail="User not found")

        insert_response = supabase.table("eco_actions").insert(data.dict()).execute()
        current_points = user_check.data[0].get("points", 0)
        new_total = current_points + data.points
        update_response = supabase.table("profiles").update({"points": new_total}).eq("id", data.user_id).execute()

        return {"message": f"Logged '{data.name}' and updated user points.", "action": insert_response.data, "new_total_points": new_total}
    except Exception as e:
        logger.error(f"Error in /log-action: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")

@app.post("/chat")
def chat_endpoint(chat: ChatRequest):
    try:
        eco_data = supabase.table("eco_actions").select("carbon_saved", "water_saved", "waste_saved", "energy_saved").eq("user_id", chat.user_id).execute()
        if not eco_data.data:
            raise HTTPException(status_code=404, detail="No eco actions found for user")

        totals = {
            "carbon_saved": sum([row.get("carbon_saved", 0) or 0 for row in eco_data.data]),
            "water_saved": sum([row.get("water_saved", 0) or 0 for row in eco_data.data]),
            "waste_saved": sum([row.get("waste_saved", 0) or 0 for row in eco_data.data]),
            "energy_saved": sum([row.get("energy_saved", 0) or 0 for row in eco_data.data]),
        }

        # Ici tu peux soit appeler OpenAI, soit utiliser get_tip_for_action
        # Exemple fallback rule-based :
        reply = get_tip_for_action(chat.message)

        return {"reply": reply, "totals": totals}
    except Exception as e:
        logger.error(f"Error in /chat: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")

@app.post("/basic_chat")
def basic_chat(request: ChatRequest):
    user_input = request.message.lower()
    if "bike" in user_input:
        response = "That's awesome! Biking is a great way to reduce your carbon footprint."
    elif "recycle" in user_input:
        response = "Recycling is key! Make sure to clean plastics before binning them."
    else:
        response = "I'm here to help you make eco-friendly choices! Ask me anything."
    return {"reply": response}
