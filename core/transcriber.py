
import whisper
import os
import requests
from pydub import AudioSegment
from dotenv import load_dotenv

load_dotenv()


WHISPER_MODEL=os.getenv('WHISPER_MODEL','small')

SARVAM_PIECE_SECONDS=25

SARVAM_API_KEY=os.getenv('SARVAM_API_KEY')
SARVAM_SST_TRANSLATE_URL='https://api.sarvam.ai/speech-to-text-translate'
SARVAM_MODEL=os.getenv("SARVAM_STT_MODEL", "saaras:v2.5")

_model=None

def load_model():
    global _model

    # downloads the model only once rest time it wont download
    if _model is None:
        print(f'Loading Whisper Model : {WHISPER_MODEL} ...')
        _model=whisper.load_model(WHISPER_MODEL)
        print('Whisper model loaded ...')
    return _model



def transcribe_chunk_whisper(chunk_path:str)->str:
    model=load_model()

    result=model.transcribe(chunk_path, task='transcribe')
    return result['text']



def _send_to_sarvam(piece_path: str) -> str:
    """Send one <=30s WAV file to Sarvam and return English transcript."""

    headers = {
        'api-subscription-key': SARVAM_API_KEY
    }

    with open(piece_path, 'rb') as f:

        files = {
            'file': (
                os.path.basename(piece_path),
                f,
                'audio/wav'
            )
        }

        data = {
            'model': 'saaras:v4',
            'mode': 'translate'
        }

        response = requests.post(
            'https://api.sarvam.ai/speech-to-text',
            headers=headers,
            files=files,
            data=data,
            timeout=120
        )

    if not response.ok:
        print(f"Sarvam Error: {response.status_code}")
        print(response.text)
        response.raise_for_status()

    result = response.json()

    print("Detected language:", result.get("language_code"))

    return result.get("transcript", "")





def transcribe_chunk_sarvam(chunk_path:str)->str:
    '''
    sarvam sync api only accepts <=30s audio, we split this chunk into 25 second pieces, send each separately and join the transcript
    '''

    if not SARVAM_API_KEY:
        raise RuntimeError('sarvam api key not set / .env')

    audio=AudioSegment.from_wav(chunk_path)
    pieces_ms=SARVAM_PIECE_SECONDS*1000

    full_text=''
    total_pieces=(len(audio)+pieces_ms-1)//pieces_ms

    for i, start in enumerate(range(0,len(audio),pieces_ms)):
        piece=audio[start:start+pieces_ms]
        piece_path=f'{chunk_path}_sv_{i}.wav'
        piece.export(piece_path,format='wav')

        try:
            print(f'    -> SARVAM piece {i+1}/{total_pieces} ...')
            full_text+=_send_to_sarvam(piece_path)+' '
        finally:
            if os.path.exists(piece_path):
                os.remove(piece_path)
    return full_text.strip()





def transcribe_chunk(chunk_path:str, language:str='english')->str:
    '''
    Route the chunk to suitable engine depending on whether the language is hinglish or english
    '''

    if language.lower()=='english':
        return transcribe_chunk_whisper(chunk_path)
    return transcribe_chunk_sarvam(chunk_path)


    

def transcribe_all(chunks:list, language:str='english')->str:

    full_transcript = "" 

    engine = "Sarvam AI" if language.lower() == "hinglish" else "Whisper"
    print(f"Using {engine} for transcription.")

    for i, chunk in enumerate(chunks):  

        print(f"Transcribing chunk {i + 1}/{len(chunks)}...")

        text = transcribe_chunk(chunk, language=language)  

        full_transcript += text + " "  

    print("Transcription complete.")

    return full_transcript.strip()  