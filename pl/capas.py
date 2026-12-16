"""Profundidad 2.5D: separa el sujeto del fondo para moverlos a distinta velocidad.

- primer plano: recorte del sujeto con transparencia (rembg)
- fondo: la misma imagen con el sujeto borrado y rellenado (OpenCV inpaint)
Si falta alguna librería, la escena queda plana con movimiento de cámara normal.
"""
import os


def separar(origen: str, dir_salida: str, nombre: str) -> tuple[str, str] | None:
    pp = os.path.join(dir_salida, f"{nombre}_pp.png")
    fondo = os.path.join(dir_salida, f"{nombre}_fondo.jpg")
    if os.path.exists(pp) and os.path.exists(fondo):
        return pp, fondo
    try:
        import cv2
        import numpy as np
        from PIL import Image
        from rembg import new_session, remove
    except Exception as e:  # noqa: BLE001
        print(f"  capas 2.5D desactivadas ({e})")
        return None

    img = Image.open(origen).convert("RGB")
    sesion = new_session("isnet-general-use")
    recorte = remove(img, session=sesion, post_process_mask=True)
    alfa = np.array(recorte.split()[-1])
    cobertura = (alfa > 128).mean()
    if cobertura < 0.03 or cobertura > 0.7:
        print(f"  capas: sujeto poco claro (cobertura {cobertura:.2f}), escena plana")
        return None
    recorte.save(pp)

    mascara = (alfa > 20).astype("uint8") * 255
    mascara = cv2.dilate(mascara, np.ones((25, 25), np.uint8))
    bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    chico = cv2.resize(bgr, None, fx=0.5, fy=0.5)
    m_chica = cv2.resize(mascara, None, fx=0.5, fy=0.5)
    relleno = cv2.inpaint(chico, m_chica, 9, cv2.INPAINT_TELEA)
    relleno = cv2.resize(relleno, (bgr.shape[1], bgr.shape[0]))
    m3 = cv2.GaussianBlur(mascara, (41, 41), 0)[..., None] / 255.0
    final = (bgr * (1 - m3) + relleno * m3).astype("uint8")
    cv2.imwrite(fondo, final, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return pp, fondo
