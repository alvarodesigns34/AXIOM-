// Utilidades JPEG compartidas: el servidor rechaza imágenes con EXIF, XMP, ICC o comentarios.

/** Elimina segmentos APP1-APP15 (EXIF, XMP, ICC) y comentarios (COM) de un JPEG real en base64. */
export function cleanJpegSegments(dataUrl: string): string {
  const prefix = 'data:image/jpeg;base64,';
  if (!dataUrl.startsWith(prefix)) return dataUrl;
  try {
    const bin = atob(dataUrl.slice(prefix.length));
    if (bin.length < 4 || bin.charCodeAt(0) !== 0xff || bin.charCodeAt(1) !== 0xd8) return dataUrl;
    let out = bin.slice(0, 2);
    let i = 2;
    while (i + 4 <= bin.length) {
      if (bin.charCodeAt(i) !== 0xff) return dataUrl;
      const type = bin.charCodeAt(i + 1);
      if (type === 0xda) { out += bin.slice(i); break; }
      const length = bin.charCodeAt(i + 2) * 256 + bin.charCodeAt(i + 3);
      if (length < 2 || i + 2 + length > bin.length) return dataUrl;
      const keep = !((type >= 0xe1 && type <= 0xef) || type === 0xfe);
      if (keep) out += bin.slice(i, i + 2 + length);
      i += 2 + length;
    }
    return prefix + btoa(out);
  } catch {
    return dataUrl;
  }
}
