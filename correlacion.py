import math
from collections import Counter


def rangos(valores):
    """Rangos desde 1; los empates reciben el rango promedio."""
    orden = sorted(valores)
    cuenta = Counter(orden)
    return [orden.index(v) + (cuenta[v] + 1) / 2 for v in valores]


def spearman(x, y):
    rx, ry = rangos(x), rangos(y)
    media = (len(x) + 1) / 2
    num = sum((a - media) * (b - media) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - media) ** 2 for a in rx) * sum((b - media) ** 2 for b in ry))
    r = max(-1.0, min(1.0, num / den))
    return r, p_valor_t(r, len(x) - 2)


def p_valor_t(r, gl):
    """p bilateral de la t de Student con gl grados de libertad (sen(theta) = |r|)."""
    s = abs(r)
    c2 = 1 - s * s
    impar = gl % 2
    termino = math.sqrt(c2) if impar else 1.0
    suma = 0.0
    for k in range(gl // 2):
        suma += termino
        factor = (2 * k + 2) / (2 * k + 3) if impar else (2 * k + 1) / (2 * k + 2)
        termino *= factor * c2
    area = 2 / math.pi * (math.asin(s) + s * suma) if impar else s * suma
    return max(0.0, min(1.0, 1 - area))


def kendall(x, y):
    """Tau-b, con p-valor por aproximación normal corregida por empates."""
    n = len(x)
    s = 0
    for i in range(n):
        for j in range(i + 1, n):
            signo_x = (x[j] > x[i]) - (x[j] < x[i])
            signo_y = (y[j] > y[i]) - (y[j] < y[i])
            s += signo_x * signo_y

    tx, ty = Counter(x).values(), Counter(y).values()
    pares = n * (n - 1) / 2
    px = sum(t * (t - 1) / 2 for t in tx)
    py = sum(t * (t - 1) / 2 for t in ty)
    tau = s / math.sqrt((pares - px) * (pares - py))

    def suma(grupos, f):
        return sum(f(t) for t in grupos)

    base = lambda t: t * (t - 1) * (2 * t + 5)
    var = (base(n) - suma(tx, base) - suma(ty, base)) / 18
    var += 4 * px * py / (2 * n * (n - 1))
    triple = lambda t: t * (t - 1) * (t - 2)
    var += suma(tx, triple) * suma(ty, triple) / (9 * triple(n))
    p = math.erfc(abs(s) / math.sqrt(var) / math.sqrt(2))
    return max(-1.0, min(1.0, tau)), p


METODOS = {"spearman": spearman, "kendall": kendall}


def calcular_correlacion(x, y, metodo, alfa=0.05):
    coeficiente, p_valor = METODOS[metodo](x, y)
    coeficiente, p_valor = float(coeficiente), float(p_valor)
    significativo = p_valor < alfa

    if coeficiente > 0:
        direccion = "positiva"
    elif coeficiente < 0:
        direccion = "negativa"
    else:
        direccion = "nula"

    if significativo:
        conclusion = f"Existe asociación {direccion} estadísticamente significativa"
    else:
        conclusion = "No hay evidencia suficiente de asociación entre las variables"

    return {
        "metodo": metodo,
        "n": len(x),
        "coeficiente": round(coeficiente, 6),
        "p_valor": float(f"{p_valor:.6g}"),
        "alfa": alfa,
        "significativo": significativo,
        "direccion": direccion,
        "conclusion": conclusion,
    }
