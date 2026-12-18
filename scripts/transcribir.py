import sys, os, glob, requests
k=os.environ["GROQ_API_KEY"]
for f in sorted(glob.glob(sys.argv[1]+"/3_*.mp3")):
    r=requests.post("https://api.groq.com/openai/v1/audio/transcriptions",headers={"Authorization":f"Bearer {k}"},
                    files={"file":(os.path.basename(f),open(f,"rb"),"audio/mpeg")},data={"model":"whisper-large-v3-turbo","language":"es"},timeout=120)
    print("TRANSCRIPCION", os.path.basename(f), r.json().get("text","")[:160])
