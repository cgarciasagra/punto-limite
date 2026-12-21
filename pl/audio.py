import os
"""Diseño de sonido por capas, generado por código (sin derechos de autor).

Capas, de abajo hacia arriba:
1. Música: colchón armónico según el clima de la escena (tensión, triste, cálida, esperanza),
   con reverberación larga y cambios suaves entre climas.
2. Ambiente de cada escena: mar rompiendo en la costa, oleaje abierto, viento en ráfagas,
   lluvia, tormenta, fuego, interior (cabaña con el viento afuera).
3. Efectos: golpe grave en cada revelación, precedido por un "aire" que crece y un silencio
   breve; roces en los cambios de escena; tics de los contadores.
4. Voz, siempre encima: el resto baja solo cuando alguien habla.
"""
import wave

import numpy as np

SR = 48000
rng = np.random.default_rng(7)


# ---------------------------------------------------------------- básicos
def _ruido_color(n: int, exponente: float, bajo: float = 20, alto: float = 16000) -> np.ndarray:
    """Ruido con pendiente espectral 1/f^exponente entre dos frecuencias (vía FFT)."""
    espectro = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    forma = np.where((f > bajo) & (f < alto), 1 / np.maximum(f, 1) ** (exponente / 2), 0)
    x = np.fft.irfft(espectro * forma, n)
    return x / (np.abs(x).max() + 1e-9)


def _lfo(n: int, hz: float, prof: float, fase: float = 0) -> np.ndarray:
    t = np.arange(n) / SR
    return 1 - prof / 2 + prof / 2 * np.sin(2 * np.pi * hz * t + fase)


def _rafagas(n: int, velocidad: float = 0.12, semilla: int = 0) -> np.ndarray:
    """Envolvente irregular (suma de senos lentos) para ráfagas de viento y olas."""
    t = np.arange(n) / SR
    r = np.random.default_rng(semilla)
    e = sum(np.sin(2 * np.pi * velocidad * k * t + r.uniform(0, 6)) / k for k in (1, 1.7, 2.9, 4.3))
    e = (e - e.min()) / (np.ptp(e) + 1e-9)
    return e


def _reverb(x: np.ndarray, segundos: float = 2.8, mezcla: float = 0.35) -> np.ndarray:
    n_ir = int(segundos * SR)
    t = np.arange(n_ir) / SR
    ir = rng.standard_normal(n_ir) * np.exp(-t * 6.9 / segundos)
    ir[0] = 0
    ir /= np.sqrt((ir ** 2).sum())
    n = len(x) + n_ir
    m = 1 << (n - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(ir, m), m)[:len(x)]
    return x * (1 - mezcla) + y * mezcla * 2.2


def _paso_bajo(x: np.ndarray, hz: float) -> np.ndarray:
    n = len(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    return np.fft.irfft(np.fft.rfft(x) / (1 + (f / hz) ** 4), n)


# ---------------------------------------------------------------- ambientes
def ambiente(tipo: str, n: int) -> np.ndarray:
    if tipo == "lluvia":
        base = _ruido_color(n, 0.6, 400, 12000) * 0.5
        gotas = np.zeros(n)
        idx = rng.integers(0, n, size=int(n / SR * 90))
        gotas[idx] = rng.uniform(0.2, 0.6, size=idx.size)
        gotas = np.convolve(gotas, np.exp(-np.arange(200) / 25), "same")
        return base * _lfo(n, 0.07, 0.4) + gotas * 0.25 + _ruido_color(n, 2.0, 30, 400) * 0.25
    if tipo == "mar":
        # olas que rompen en la costa cada 6 a 10 s: subida, golpe, espuma que se retira
        x = np.zeros(n)
        t0 = rng.uniform(0, 3)
        while t0 * SR < n:
            largo = int(rng.uniform(5.5, 8.5) * SR)
            tt = np.arange(largo) / SR
            env = np.where(tt < 1.6, (tt / 1.6) ** 2, np.exp(-(tt - 1.6) * 0.9))
            ola = _ruido_color(largo, 1.3, 60, 9000) * env * rng.uniform(0.6, 1.0)
            espuma = _ruido_color(largo, 0.4, 1500, 14000) * np.clip(np.exp(-(tt - 2.2) * 0.7) * (tt > 1.6), 0, 1) * .35
            i = int(t0 * SR)
            seg = (ola + espuma)[: n - i]
            x[i:i + len(seg)] += seg
            t0 += rng.uniform(6, 10)
        fondo = _ruido_color(n, 2.0, 25, 500) * 0.45
        return x * 0.9 + fondo
    if tipo == "oleaje":
        mar = _ruido_color(n, 1.8, 25, 1800) * (0.35 + 0.65 * _rafagas(n, 0.08, 3))
        chapoteo = _ruido_color(n, 0.8, 600, 6000) * _rafagas(n, 0.5, 4) ** 3 * 0.3
        return mar + chapoteo
    if tipo == "viento":
        env = 0.25 + 0.75 * _rafagas(n, 0.07, 5)
        silbido = _ruido_color(n, 1.0, 700, 2600) * env ** 2 * 0.35
        return _ruido_color(n, 1.4, 100, 2500) * env * 0.7 + silbido + _ruido_color(n, 2.0, 25, 300) * 0.3
    if tipo == "tormenta":
        mar = _ruido_color(n, 1.8, 25, 1500) * _lfo(n, 0.11, 0.8)
        viento = ambiente("viento", n) * 1.2
        truenos = np.zeros(n)
        for _ in range(max(1, int(n / SR / 9))):
            i = int(rng.uniform(0, max(1, n - 4 * SR)))
            largo = int(4 * SR)
            tt = np.arange(largo) / SR
            truenos[i:i + largo] += _ruido_color(largo, 2.2, 20, 400) * np.exp(-tt * 1.2) * (tt > 0.05)
        return mar * 0.7 + viento * 0.6 + ambiente("lluvia", n) * 0.4 + truenos * 0.8
    if tipo in ("fuego", "brasas"):
        rugido = _ruido_color(n, 1.6, 60, 1200) * 0.35 * _lfo(n, 0.3, 0.3)
        chispas = np.zeros(n)
        idx = rng.integers(0, n, size=int(n / SR * 16))
        chispas[idx] = rng.uniform(0.3, 1.0, size=idx.size)
        chispas = np.convolve(chispas, rng.standard_normal(120) * np.exp(-np.arange(120) / 20), "same")
        return rugido + chispas * 0.35
    if tipo == "interior":
        # tono de sala: aire de la habitación y la calle apagada detrás de las paredes. Sin chispas de fuego
        # (antes llevaba el ambiente "fuego" y en un banco o un juzgado sonaba como una descarga eléctrica).
        afuera = _paso_bajo(ambiente("viento", n), 350) * 0.5
        sala = _ruido_color(n, 1.0, 80, 2500) * 0.12 * _lfo(n, 0.05, 0.3)
        return afuera + sala + _ruido_color(n, 2.0, 40, 200) * 0.15
    return np.zeros(n)


# ---------------------------------------------------------------- música
NOTAS = {"A1": 55.0, "C2": 65.41, "D2": 73.42, "E2": 82.41, "F2": 87.31, "G2": 98.0, "A2": 110.0, "Bb2": 116.54,
         "C3": 130.81, "D3": 146.83, "E3": 164.81, "F3": 174.61, "G3": 196.0, "A3": 220.0, "Bb3": 233.08,
         "C4": 261.63, "D4": 293.66, "E4": 329.63, "G4": 392.0, "A4": 440.0}
CLIMAS = {
    "tension": {"acordes": [["A1", "E2", "A2", "Bb2"], ["A1", "E2", "A2", "C3"]], "dur": 9, "brillo": 600, "pulso": 0.9},
    "triste": {"acordes": [["A1", "E2", "C3", "A3"], ["F2", "C3", "A3"], ["C2", "G2", "E3"], ["G2", "D3", "Bb3"]],
               "dur": 7, "brillo": 900, "pulso": 0},
    "calida": {"acordes": [["C2", "G2", "E3", "C4"], ["A1", "E2", "C3", "A3"], ["F2", "C3", "A3"], ["G2", "D3", "G3"]],
               "dur": 6, "brillo": 1300, "pulso": 0},
    "esperanza": {"acordes": [["F2", "C3", "A3", "C4"], ["C2", "G2", "E3", "G4"], ["G2", "D3", "G3", "D4"],
                              ["A1", "E2", "C3", "E4"]], "dur": 5, "brillo": 1800, "pulso": 0},
}


def _acorde(notas: list, n: int, brillo: float) -> np.ndarray:
    t = np.arange(n) / SR
    x = np.zeros(n)
    for nota in notas:
        f0 = NOTAS[nota]
        for desafine in (-0.18, 0.21):
            f = f0 * 2 ** (desafine / 12)
            for k in range(1, 7):
                if f * k > brillo * 2.5:
                    break
                x += np.sin(2 * np.pi * f * k * t + rng.uniform(0, 6)) / k ** 1.4 * np.exp(-(f * k) / brillo)
    return x


def musica(clima: str, n: int) -> np.ndarray:
    c = CLIMAS.get(clima)
    if not c or n <= 0:
        return np.zeros(n)
    x = np.zeros(n)
    paso = int(c["dur"] * SR)
    cruce = int(2.5 * SR)
    i, k = 0, 0
    while i < n:
        largo = min(paso + cruce, n - i)
        tt = np.arange(largo) / SR
        env = np.minimum(1, tt / 2.5) * np.minimum(1, (largo / SR - tt) / 2.5 + 1e-3)
        x[i:i + largo] += _acorde(c["acordes"][k % len(c["acordes"])], largo, c["brillo"]) * env
        i += paso
        k += 1
    x *= _lfo(n, 0.05, 0.25)
    if c["pulso"]:  # latido grave lento para la tensión
        t = np.arange(n) / SR
        fase = (t * c["pulso"]) % 1
        latido = np.sin(2 * np.pi * 42 * t) * (np.exp(-fase * 9) + 0.6 * np.exp(-np.maximum(fase - 0.18, 0) * 9) * (fase > 0.18))
        x += latido * 0.8
    return x / (np.abs(x).max() + 1e-9)


# ---------------------------------------------------------------- efectos
def golpe(n: int = int(SR * 2.6)) -> np.ndarray:
    t = np.arange(n) / SR
    f = 34 + 40 * np.exp(-t * 7)
    cuerpo = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.1)
    impacto = _ruido_color(n, 1.5, 30, 900) * np.exp(-t * 18)
    return _reverb(cuerpo * 0.9 + impacto * 0.5, 2.0, 0.25)


def aire(n: int = int(SR * 1.3)) -> np.ndarray:
    """Soplo que crece justo antes de un golpe (reverse swell)."""
    t = np.linspace(0, 1, n)
    return _ruido_color(n, 0.9, 300, 9000) * t ** 3


def roce(n: int = int(SR * 0.9)) -> np.ndarray:
    t = np.linspace(0, 1, n)
    return _ruido_color(n, 1.0, 300, 6000) * np.sin(np.pi * t) ** 2


def tic(n: int = int(SR * 0.06)) -> np.ndarray:
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * 1400 * t) * np.exp(-t * 90)


# ---------------------------------------------------------------- mezcla
def _leer(wav: str) -> np.ndarray:
    with wave.open(wav) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def _sumar(dest: np.ndarray, x: np.ndarray, t: float, gan: float) -> None:
    i = int(t * SR)
    if i < 0:
        x, i = x[-i:], 0
    if i >= len(dest):
        return
    x = x[: len(dest) - i]
    dest[i:i + len(x)] += x * gan


def _tramos(dest: np.ndarray, lista: list, generador, fundido: float = 1.2, desborde: float = 0.6) -> None:
    """Suma tramos (tipo, ini, fin) uniendo los consecutivos iguales para que no se corten."""
    unidos = []
    for tipo, a, b in lista:
        if unidos and unidos[-1][0] == tipo and a - unidos[-1][2] < 0.5:
            unidos[-1][2] = b
        else:
            unidos.append([tipo, a, b])
    n = dest.shape[-1]
    for tipo, a, b in unidos:
        if tipo in (None, "ninguna"):
            continue
        ia, ib = max(0, int((a - desborde) * SR)), min(n, int((b + desborde) * SR))
        largo = ib - ia
        if largo <= 0:
            continue
        env = np.ones(largo)
        k = min(int(fundido * SR), largo // 2)
        env[:k] = np.linspace(0, 1, k) ** 1.5
        env[-k:] = np.linspace(1, 0, k) ** 1.5
        for c in range(dest.shape[0]):
            dest[c, ia:ib] += generador(tipo, largo) * env


def _db(x) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-9)) if len(x) else -120.0


def _control_mezcla(salida: str, voz, mus, fondos, habla, tramos_voz) -> None:
    """Control final del sonido, sin oídos humanos: cada escena se escucha, hay música y el fondo no tapa la voz.
    Deja <salida>.control.json para el aviso de revisión."""
    import json
    mudas = [os.path.basename(w) for w, t, d in tramos_voz
             if _db(voz[int(t * SR):int((t + d) * SR)]) < -45]
    fondo = (fondos[0] + fondos[1]) / 2
    r = {"escenas_con_voz": len(tramos_voz) - len(mudas), "escenas_mudas": mudas,
         "voz_db": round(_db(voz[habla]), 1) if habla is not None else None,
         "fondo_bajo_voz_db": round(_db(voz[habla]) - _db(fondo[habla]), 1) if habla is not None else None,
         "musica": bool(np.abs(mus).max() > 0)}
    r["ok"] = not mudas and r["musica"] and (r["fondo_bajo_voz_db"] is None or 14 <= r["fondo_bajo_voz_db"] <= 20)
    with open(salida + ".control.json", "w") as f:
        json.dump(r, f, ensure_ascii=False)
    print("  control de sonido:", r, flush=True)


def mezclar(duracion: float, voces: list, ambientes: list, golpes: list, roces: list, tics: list, salida: str,
            musicas: list | None = None, bloques: list | None = None) -> None:
    n = int(duracion * SR)
    voz = np.zeros(n)
    tramos_voz = []
    for wav, t in voces:
        x = _leer(wav)
        _sumar(voz, x, t, 1.0)
        tramos_voz.append((wav, t, len(x) / SR))
    pico = np.abs(voz).max()
    if pico > 0:
        voz = voz / pico * 0.89

    amb = np.zeros((2, n))
    _tramos(amb, ambientes, ambiente)
    mus = np.zeros((1, n))
    if musicas:
        _tramos(mus, musicas, musica, fundido=3.0, desborde=1.5)
        mus[0] = _reverb(mus[0], 3.2, 0.4)
        mus[0] /= np.abs(mus[0]).max() + 1e-9

    efectos = np.zeros(n)
    silencio = np.ones(n)
    for t in golpes:
        _sumar(efectos, aire(), t - 1.3, 0.22)
        _sumar(efectos, golpe(), t, 0.85)
        # silencio breve antes de la revelación: baja música y ambiente
        a, b = int((t - 0.75) * SR), int(t * SR)
        if 0 <= a < b <= n:
            silencio[a:b] = np.minimum(silencio[a:b], np.linspace(1, 0.25, b - a))
            c = min(n, b + int(1.2 * SR))
            silencio[b:c] = np.minimum(silencio[b:c], np.linspace(0.25, 1, c - b))
    bloques = sorted(bloques or [])
    # sin ruido en cada cambio de escena (molestaba): solo un "aire" muy suave al empezar cada bloque
    for t in bloques:
        _sumar(efectos, aire(), t - 1.1, 0.07)
        a, b = int((t - 0.6) * SR), int(t * SR)
        if 0 <= a < b <= n:
            silencio[a:b] = np.minimum(silencio[a:b], np.linspace(1, 0.45, b - a))
            c = min(n, b + int(1.6 * SR))
            silencio[b:c] = np.minimum(silencio[b:c], np.linspace(0.45, 1, c - b))
    for t in tics:
        _sumar(efectos, tic(), t, 0.12)

    env_total = np.ones(n)
    k = int(1.5 * SR)
    env_total[:k] = np.linspace(0, 1, k)
    env_total[-k:] = np.linspace(1, 0, k)

    # La voz manda: ambiente y música bajan mientras alguien habla.
    hablando = np.convolve(np.abs(voz) > 0.02, np.ones(int(0.3 * SR)) / int(0.3 * SR), "same")
    ducking = 1 - 0.3 * np.clip(hablando * 3, 0, 1)

    mezcla = np.zeros((2, n))
    paneo = (0.92, 1.0)  # leve ancho estéreo en la música
    # la música lleva el clima y el ambiente es solo textura (antes el ruido tapaba a la música)
    fondos = [(amb[c] * 0.07 + mus[0] * 0.17 * paneo[c]) * ducking * silencio for c in range(2)]
    # regla fija: mientras hay voz, el fondo (ambiente + música) queda al menos 13 dB por debajo
    habla = hablando > 0.5
    if habla.any():
        rms_voz = np.sqrt(np.mean(voz[habla] ** 2))
        rms_fondo = max(np.sqrt(np.mean(f[habla] ** 2)) for f in fondos)
        tope = rms_voz * 10 ** (-14 / 20)
        piso = rms_voz * 10 ** (-20 / 20)  # y nunca tan bajo que la música desaparezca
        if rms_fondo > tope:
            fondos = [f * (tope / rms_fondo) for f in fondos]
        elif 0 < rms_fondo < piso:
            sube = min(4.0, rms_voz * 10 ** (-17 / 20) / rms_fondo)
            fondos = [f * sube for f in fondos]
    for c in range(2):
        mezcla[c] = voz + (fondos[c] + efectos) * env_total
    # limitador suave: solo toca los picos por encima de 0.8 (antes una tanh distorsionaba toda la voz)
    mag = np.abs(mezcla)
    mezcla = np.where(mag > 0.8, np.sign(mezcla) * (0.8 + 0.2 * np.tanh((mag - 0.8) / 0.2)), mezcla)
    _control_mezcla(salida, voz, mus[0], fondos, habla if habla.any() else None, tramos_voz)
    datos = (np.clip(mezcla.T, -1, 1) * 32767).astype(np.int16)
    with wave.open(salida, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(datos.tobytes())
