"""Diseño de sonido por capas, generado por código (sin derechos de autor).

Capas: zumbido grave de fondo, ambiente de cada escena (lluvia, niebla/viento,
brasas, tormenta), golpes graves en las revelaciones, roces en los cambios de
escena y la voz encima de todo.
"""
import wave

import numpy as np

SR = 48000
rng = np.random.default_rng(7)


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


def ambiente(tipo: str, n: int) -> np.ndarray:
    if tipo == "lluvia":
        base = _ruido_color(n, 0.6, 400, 12000) * 0.5
        gotas = np.zeros(n)
        idx = rng.integers(0, n, size=int(n / SR * 90))
        gotas[idx] = rng.uniform(0.2, 0.6, size=idx.size)
        gotas = np.convolve(gotas, np.exp(-np.arange(200) / 25), "same")
        return base * _lfo(n, 0.07, 0.4) + gotas * 0.25 + _ruido_color(n, 2.0, 30, 400) * 0.25
    if tipo == "tormenta":
        mar = _ruido_color(n, 1.8, 25, 1500) * _lfo(n, 0.11, 0.8)
        viento = _ruido_color(n, 1.2, 200, 3000) * _lfo(n, 0.05, 0.9, 1.3)
        return mar * 0.8 + viento * 0.5 + ambiente("lluvia", n) * 0.4
    if tipo == "niebla":
        viento = _ruido_color(n, 1.4, 150, 2500) * _lfo(n, 0.06, 0.9)
        mar = _ruido_color(n, 2.0, 25, 600) * _lfo(n, 0.09, 0.7, 2)
        return viento * 0.55 + mar * 0.5
    if tipo == "brasas":
        fuego = _ruido_color(n, 1.6, 60, 1200) * 0.35
        chispas = np.zeros(n)
        idx = rng.integers(0, n, size=int(n / SR * 14))
        chispas[idx] = rng.uniform(0.3, 1.0, size=idx.size)
        chispas = np.convolve(chispas, rng.standard_normal(120) * np.exp(-np.arange(120) / 20), "same")
        return fuego + chispas * 0.35 + _ruido_color(n, 1.4, 150, 2500) * 0.12
    return np.zeros(n)


def golpe(n: int = int(SR * 2.4)) -> np.ndarray:
    t = np.arange(n) / SR
    f = 34 + 40 * np.exp(-t * 7)
    cuerpo = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.1)
    impacto = _ruido_color(n, 1.5, 30, 900) * np.exp(-t * 18)
    return cuerpo * 0.9 + impacto * 0.5


def roce(n: int = int(SR * 0.9)) -> np.ndarray:
    t = np.linspace(0, 1, n)
    return _ruido_color(n, 1.0, 300, 6000) * np.sin(np.pi * t) ** 2


def tic(n: int = int(SR * 0.06)) -> np.ndarray:
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * 1400 * t) * np.exp(-t * 90)


def zumbido(n: int) -> np.ndarray:
    t = np.arange(n) / SR
    x = sum(a * np.sin(2 * np.pi * f * t + p) for f, a, p in [(55, 1, 0), (82.4, .6, 1), (110.3, .35, 2), (164.6, .15, .5)])
    return x * _lfo(n, 0.03, 0.5) / 2.1


def _leer(wav: str) -> np.ndarray:
    with wave.open(wav) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    return x


def _sumar(dest: np.ndarray, x: np.ndarray, t: float, gan: float) -> None:
    i = int(t * SR)
    if i >= len(dest):
        return
    x = x[: len(dest) - i]
    dest[i:i + len(x)] += x * gan


def mezclar(duracion: float, voces: list, ambientes: list, golpes: list, roces: list, tics: list, salida: str) -> None:
    n = int(duracion * SR)
    voz = np.zeros(n)
    for wav, t in voces:
        _sumar(voz, _leer(wav), t, 1.0)
    pico = np.abs(voz).max()
    if pico > 0:
        voz = voz / pico * 0.89

    amb = np.zeros((2, n))
    fade = int(0.8 * SR)
    for tipo, a, b in ambientes:
        ia, ib = max(0, int((a - 0.4) * SR)), min(n, int((b + 0.4) * SR))
        largo = ib - ia
        if largo <= 0 or tipo == "ninguna":
            continue
        env = np.ones(largo)
        k = min(fade, largo // 2)
        env[:k] = np.linspace(0, 1, k)
        env[-k:] = np.linspace(1, 0, k)
        for c in range(2):
            amb[c, ia:ib] += ambiente(tipo, largo) * env

    efectos = np.zeros(n)
    for t in golpes:
        _sumar(efectos, golpe(), t, 0.85)
    for t in roces:
        _sumar(efectos, roce(), t - 0.45, 0.18)
    for t in tics:
        _sumar(efectos, tic(), t, 0.12)

    base = zumbido(n) * 0.09
    env_total = np.ones(n)
    k = int(1.5 * SR)
    env_total[:k] = np.linspace(0, 1, k)
    env_total[-k:] = np.linspace(1, 0, k)

    # La voz manda: el ambiente baja un poco mientras alguien habla.
    hablando = np.convolve(np.abs(voz) > 0.02, np.ones(int(0.3 * SR)) / int(0.3 * SR), "same")
    ducking = 1 - 0.45 * np.clip(hablando * 3, 0, 1)

    mezcla = np.zeros((2, n))
    for c in range(2):
        mezcla[c] = voz + (amb[c] * 0.16 * ducking + base + efectos) * env_total
    mezcla = np.tanh(mezcla * 1.1) / np.tanh(1.1)
    datos = (np.clip(mezcla.T, -1, 1) * 32767).astype(np.int16)
    with wave.open(salida, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(datos.tobytes())
