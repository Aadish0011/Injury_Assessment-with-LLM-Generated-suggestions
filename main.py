from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional, List, Dict
import uvicorn, re
from word2number import w2n
from llama_cpp import Llama

MODEL_PATH = "./tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf"
llm = Llama(model_path=MODEL_PATH, n_ctx=2048, n_threads=4, n_gpu_layers=20)

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", response_class=HTMLResponse)
async def home():
    return FileResponse("templates/index.html")

assessment_questions = [
    "What type of pain are you feeling? (e.g., sharp, dull, throbbing, burning)",
    "Which body part(s) are affected?",
    "How many days have you experienced this pain?",
    "Do you have any other symptoms like swelling, numbness, or redness?"
]

@app.get("/questions")
async def get_questions():
    return {"questions": assessment_questions}

def extract_pain_type(text):
    keywords = ['sharp', 'dull', 'burning', 'ache', 'throbbing', 'mild', 'severe', 'pain']
    lower = text.lower()
    for kw in keywords:
        if kw in lower:
            return kw if kw != "pain" else "general pain"
    return "mild"

def extract_duration(text):
    lower = text.lower()
    m = re.search(r'(\d+)', lower)
    if m:
        return int(m.group(1))
    try:
        tokens = lower.split()
        for token in tokens:
            try:
                return w2n.word_to_num(token)
            except:
                continue
    except:
        pass
    return 1

def classify_risk(intensity: int, duration_days: int, pain_type: Optional[str]):
    score = intensity
    if duration_days > 3:
        score += 3
    elif duration_days > 1:
        score += 2
    else:
        score += 1
    if pain_type and pain_type.lower() in ['sharp', 'severe', 'throbbing', 'burning']:
        score += 3
    if score >= 8:
        return "High", score, "fatal"
    elif score >= 5:
        return "Medium", score, "non-fatal"
    else:
        return "Low", score, "non-fatal"

def doctor_recommendation(pain_type, symptoms, location):
    pain = pain_type.lower() if pain_type else ""
    symp = symptoms.lower() if symptoms else ""
    loc = location.lower() if location else ""
    rec = "General Practitioner"
    if any(k in pain for k in ['sharp', 'severe', 'throbbing', 'burning']):
        if "joint" in loc or "knee" in loc or "foot" in loc or "hand" in loc:
            rec = "Orthopedic Specialist"
        elif "head" in loc or "neck" in loc:
            rec = "Neurologist"
        elif "chest" in loc:
            rec = "Cardiologist"
        else:
            rec = "Specialist"
    if "swelling" in symp or "numbness" in symp or "redness" in symp:
        rec = "Orthopedic Specialist or Rheumatologist"
    if "back" in loc:
        rec = "Physiatrist or Orthopedic Specialist"
    if "abdomen" in loc:
        rec = "Gastroenterologist"
    return rec

def generate_recommendations(pain_type: str, duration_days: int, other_symptoms: Optional[str], location: Optional[str]):
    recs = []
    pt = pain_type.lower()
    if any(w in pt for w in ['sharp', 'severe', 'throbbing']):
        recs.append("Consult a doctor immediately for possible serious injury.")
    if other_symptoms and any(s in other_symptoms.lower() for s in ['swelling', 'numbness', 'redness']):
        recs.append("Consider getting medical imaging to assess injury severity.")
    if 'knee' in (other_symptoms or "").lower() or 'joint' in (other_symptoms or "").lower():
        recs.append("Apply ice and keep the joint elevated to reduce inflammation.")
    if duration_days > 3:
        recs.append("See a healthcare professional if pain persists beyond a few days.")
    if not recs:
        recs.append("Rest the affected area and monitor symptoms. Consult a doctor if symptoms worsen.")

    doc_reco = doctor_recommendation(pain_type, other_symptoms, location)
    recs.append(f"Recommended specialist to consult: {doc_reco}")

    return recs

class PainInput(BaseModel):
    text_input: Optional[str] = None
    selected_regions: Optional[List[str]] = []
    answers: Optional[Dict[str, str]] = None

class RiskScoreResponse(BaseModel):
    risk_level: str
    risk_score: int
    category: str
    recommendations: List[str]
    pain_location: Optional[str]
    pain_type: Optional[str]
    duration_days: int
    ai_advice: Optional[str] = None

@app.post("/assess_pain", response_model=RiskScoreResponse)
async def assess_pain(data: PainInput):
    if data.answers:
        raw_pain_type = data.answers.get(assessment_questions[0], "")
        raw_location = data.answers.get(assessment_questions[1], "")
        raw_duration = data.answers.get(assessment_questions[2], "")
        other_symptoms = data.answers.get(assessment_questions[3], "")

        pain_type = extract_pain_type(raw_pain_type)
        pain_location = raw_location.strip()
        duration_days = extract_duration(raw_duration)

        intensity_map = {
            'mild': 2, 'light': 2, 'low': 2,
            'moderate': 5, 'medium': 5,
            'general pain': 5,
            'severe': 8, 'high': 8, 'intense': 9,
            'sharp': 7, 'throbbing': 7, 'burning': 7
        }
        intensity = intensity_map.get(pain_type.lower(), 3)

        risk_level, score, category = classify_risk(intensity, duration_days, pain_type)
        recs = generate_recommendations(pain_type, duration_days, other_symptoms, pain_location)

        ai_reply = ""
        try:
            chat_prompt = [
                {"role": "system", "content": "You are a helpful medical assistant providing safe, non-diagnostic injury advice and doctor recommendations."},
                {"role": "user", "content": f"I have {pain_type} pain in my {pain_location} for {duration_days} days with symptoms: {other_symptoms}. Risk level is {risk_level}. What advice do you give?"}
            ]
            out = llm.create_chat_completion(messages=chat_prompt, temperature=0.7, max_tokens=400)
            ai_reply = out['choices'][0]['message']['content'] if 'choices' in out else ""
        except Exception as e:
            ai_reply = f"(AI generation failed: {e})"

        return RiskScoreResponse(
            risk_level=risk_level, risk_score=score, category=category,
            recommendations=recs, pain_location=pain_location,
            pain_type=pain_type, duration_days=duration_days,
            ai_advice=ai_reply
        )

    return RiskScoreResponse(
        risk_level="Low", risk_score=3, category="non-fatal",
        recommendations=["Rest and hydrate"], pain_location="unknown",
        pain_type="mild", duration_days=1,
        ai_advice=None
    )

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
