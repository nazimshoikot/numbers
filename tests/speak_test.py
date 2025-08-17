import pyttsx3
from num2words import num2words

def speak_numbers(numbers, convert_to_words=True):
    engine = pyttsx3.init()
    # (you can tweak rate/volume/voice here if you like)
    engine.setProperty('rate', 150)      # speaking speed (words per minute)
    engine.setProperty('volume', 1.0)    # volume 0.0 to 1.0

    full_text = ""
    for n in numbers:
        text = num2words(n)
        full_text += f" {text}," 
    print(f"Speaking: {full_text}")
    engine.say(full_text)

    engine.runAndWait()
    engine.stop()

if __name__ == "__main__":
    nums = [5, 42, 12, 3, 23, 76]
    speak_numbers(nums, convert_to_words=True)
    nums = [15, 2, 2, 23, 0, 76]
    speak_numbers(nums, convert_to_words=True)
