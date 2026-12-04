export type Matriz = number[][];
export const ceros = (n: number, m: number): Matriz =>
  Array.from({length: n}, () => Array<number>(m).fill(0));
export const identidad = (n: number): Matriz => ceros(n, n).map((fila, i) => fila.map((_, j) => +(i === j)));
export const punto = (a: number[], b: number[]): number => a.reduce((s, v, i) => s + v * b[i]!, 0);
export const transpuesta = (a: Matriz): Matriz => a[0]!.map((_, j) => a.map(f => f[j]!));
export const producto = (a: Matriz, b: Matriz): Matriz => {
  const bt = transpuesta(b);
  return a.map(f => bt.map(c => punto(f, c)));
};

/** Cholesky con detección de rango numérico insuficiente. */
export function cholesky(a: Matriz): Matriz {
  const n = a.length, l = ceros(n, n);
  const escala = Math.max(...a.map((f, i) => Math.abs(f[i]!)));
  for (let i = 0; i < n; i++) {
    for (let j = 0; j <= i; j++) {
      let x = a[i]![j]!;
      for (let k = 0; k < j; k++) x -= l[i]![k]! * l[j]![k]!;
      if (i === j && !(x > escala * 1e-14)) throw new RangeError('Sistema de rango insuficiente');
      l[i]![j] = i === j ? Math.sqrt(x) : x / l[j]![j]!;
    }
  }
  return l;
}

export function resolver(l: Matriz, b: number[]): number[] {
  const n = b.length, x = b.slice();
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < i; j++) x[i] = x[i]! - l[i]![j]! * x[j]!;
    x[i] = x[i]! / l[i]![i]!;
  }
  for (let i = n - 1; i >= 0; i--) {
    for (let j = i + 1; j < n; j++) x[i] = x[i]! - l[j]![i]! * x[j]!;
    x[i] = x[i]! / l[i]![i]!;
  }
  return x;
}

export function inversa(l: Matriz): Matriz {
  return transpuesta(identidad(l.length).map(e => resolver(l, e)));
}

/** Menor autovector simétrico de AᵀA para el DLT normalizado. */
export function menorAutovector(a: Matriz): number[] {
  const n = a.length, v = identidad(n);
  for (let vuelta = 0; vuelta < 70; vuelta++) {
    let cambio = 0;
    for (let i = 0; i < n - 1; i++) {
      for (let j = i + 1; j < n; j++) {
        const fuera = a[i]![j]!;
        if (Math.abs(fuera) < 1e-13) continue;
        cambio = Math.max(cambio, Math.abs(fuera));
        const seccion = (a[j]![j]! - a[i]![i]!) / (2 * fuera);
        const t = (seccion >= 0 ? 1 : -1) / (Math.abs(seccion) + Math.hypot(1, seccion));
        const c = 1 / Math.hypot(1, t), s = t * c;
        a[i]![i] = a[i]![i]! - t * fuera;
        a[j]![j] = a[j]![j]! + t * fuera;
        a[i]![j] = a[j]![i] = 0;
        for (let k = 0; k < n; k++) {
          if (k !== i && k !== j) {
            const x = a[k]![i]!, y = a[k]![j]!;
            a[i]![k] = a[k]![i] = c * x - s * y;
            a[j]![k] = a[k]![j] = s * x + c * y;
          }
          const x = v[k]![i]!, y = v[k]![j]!;
          v[k]![i] = c * x - s * y;
          v[k]![j] = s * x + c * y;
        }
      }
    }
    if (!cambio) break;
  }
  const orden = a.map((f, i) => [f[i]!, i]).sort((x, y) => x[0]! - y[0]!);
  if (!(orden[1]![0]! > orden[n - 1]![0]! * 1e-10)) throw new RangeError('Geometría degenerada');
  return v.map(f => f[orden[0]![1]!]!);
}

export function derivada(f: (x: number[]) => number[], x: number[]): Matriz {
  return transpuesta(x.map((v, i) => {
    const h = Math.max(1, Math.abs(v)) * 1e-5;
    const a = x.slice(), b = x.slice();
    a[i] = v + h;
    b[i] = v - h;
    const u = f(a), w = f(b);
    return u.map((r, k) => (r - w[k]!) / (2 * h));
  }));
}

export function gaussiana(semilla: number): () => number {
  let estado = semilla >>> 0;
  let guardada: number | undefined;
  const uniforme = () => {
    estado = (Math.imul(1664525, estado) + 1013904223) >>> 0;
    return (estado + .5) / 2 ** 32;
  };
  return () => {
    if (guardada !== undefined) {
      const valor = guardada;
      guardada = undefined;
      return valor;
    }
    const radio = Math.sqrt(-2 * Math.log(uniforme())), angulo = 2 * Math.PI * uniforme();
    guardada = radio * Math.sin(angulo);
    return radio * Math.cos(angulo);
  };
}
