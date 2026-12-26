"""Generate a clearly labelled, synthetic document for tests and demonstration."""
from io import BytesIO
from PIL import Image,ImageDraw,ImageFont


def sample_image():
    image=Image.new("RGB",(1024,1360),"white")
    draw=ImageDraw.Draw(image)
    regular=ImageFont.load_default(size=36)
    strong=ImageFont.load_default(size=48)
    draw.text((94,90),"FATURA FT 2026/42",font=strong,fill="black")
    draw.text((94,173),"SYNTHETIC TEST FIXTURE",font=regular,fill="black")
    draw.text((94,236),"Data 25/02/2026",font=regular,fill="black")
    draw.text((94,287),"Moeda EUR",font=regular,fill="black")
    for y,columns in [(480,("Artigo","Qtd","Preco","Total")),(545,("Desk tray","2","10,00","20,00")),
                      (610,("Lid","1","5,00","5,00"))]:
        for x,label in zip((94,495,650,840),columns):
            draw.text((x,y),label,font=regular,fill="black")
    for y,label in [(870,"Subtotal 25,00"),(930,"Total IVA 5,75"),(1005,"Total a pagar EUR 30,75")]:
        draw.text((94,y),label,font=regular,fill="black")
    return image


def sample_bytes(format="PNG"):
    output=BytesIO()
    sample_image().save(output,format=format)
    return output.getvalue()
