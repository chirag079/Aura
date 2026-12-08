import yt_dlp
from pydub import AudioSegment
import os 

# yt_dlp is an external library to be used to process youtube audio

# asudio segment to be used for chunking the audio later on

DOWNLOAD_DIR=os.getenv('DOWNLOAD_DIR', os.path.join(os.getenv('AURA_DATA_DIR', '.'), 'downloads'))
os.makedirs(DOWNLOAD_DIR,exist_ok=1)

def download_youtube_audio(url:str)->str:
    output_path=os.path.join(DOWNLOAD_DIR,'%(title)s.%(ext)s')

    # defining configuration for the youtube audio on the basis of which we want it to be downloaded

    ydl_opts={
        'format':'bestaudio/best',
        'outtmpl':output_path,
        'postprocessors':[
            {
                'key':'FFmpegExtractAudio',
                'preferredcodec':'wav',
                'preferredquality':'192'
            }
        ],
        'quiet':1
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info=ydl.extract_info(url,download=1)
        filename=ydl.prepare_filename(info).replace('.webm','.wav').replace('.m4a','.wav')
    return filename

# sometimes the downloaded wav format has some issues like duo sound and sometimes not the quality that (wishper ai )can work with

def convert_to_wav(input_path:str)->str:
    '''convert any audio to WAV format using pydub'''
    output_path=os.path.splitext(input_path)[0]+'_converted.wav'
    audio=AudioSegment.from_file(input_path)
    audio=audio.set_channels(1).set_frame_rate(16000)
    audio.export(output_path,format='wav')
    return output_path


def chunk_audio(wav_path:str, chunk_mins:int=10)->list:
    audio=AudioSegment.from_wav(wav_path)
    chunk_ms=chunk_mins*60*1000

    chunks=[]

    for i, start in enumerate(range(0,len(audio),chunk_ms)):
        chunk=audio[start:start+chunk_ms]
        chunk_path=f'{wav_path}_chunk_{i}.wav'
        chunk.export(chunk_path, format='wav')

        chunks.append(chunk_path)

    return chunks


# a function to run entire processing pipeline and get the final result we need 

def process_input(source:str)->list:
    if source.startswith('http://') or source.startswith('https://'):
        print('detected youtube url, downloading audio ...')
        wav_path=download_youtube_audio(source)
    else:
        print('detected local file. coverting to wav ...')
        wav_path=convert_to_wav(source)

    print('Chunking audio ...')

    chunks=chunk_audio(wav_path)
    print(f'Audio Ready - {len(chunks)} chunk(s) created.')
    return chunks