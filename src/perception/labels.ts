// Etiquetas COCO del detector EfficientDet-Lite0 en español. «person» se excluye en el propio worker.
const es: Record<string, string> = {
  bicycle: 'bicicleta', car: 'coche', motorcycle: 'moto', airplane: 'avión', bus: 'autobús', train: 'tren', truck: 'camión',
  boat: 'barco', 'traffic light': 'semáforo', 'fire hydrant': 'boca de incendios', 'stop sign': 'señal de stop',
  'parking meter': 'parquímetro', bench: 'banco', bird: 'pájaro', cat: 'gato', dog: 'perro', horse: 'caballo', sheep: 'oveja',
  cow: 'vaca', elephant: 'elefante', bear: 'oso', zebra: 'cebra', giraffe: 'jirafa', backpack: 'mochila', umbrella: 'paraguas',
  handbag: 'bolso', tie: 'corbata', suitcase: 'maleta', frisbee: 'frisbi', skis: 'esquís', snowboard: 'snowboard',
  'sports ball': 'pelota', kite: 'cometa', 'baseball bat': 'bate', 'baseball glove': 'guante de béisbol', skateboard: 'monopatín',
  surfboard: 'tabla de surf', 'tennis racket': 'raqueta', bottle: 'botella', 'wine glass': 'copa', cup: 'taza', fork: 'tenedor',
  knife: 'cuchillo', spoon: 'cuchara', bowl: 'cuenco', banana: 'plátano', apple: 'manzana', sandwich: 'sándwich', orange: 'naranja',
  broccoli: 'brócoli', carrot: 'zanahoria', 'hot dog': 'perrito caliente', pizza: 'pizza', donut: 'dónut', cake: 'pastel',
  chair: 'silla', couch: 'sofá', 'potted plant': 'planta', bed: 'cama', 'dining table': 'mesa', toilet: 'inodoro', tv: 'televisor',
  laptop: 'portátil', mouse: 'ratón', remote: 'mando', keyboard: 'teclado', 'cell phone': 'móvil', microwave: 'microondas',
  oven: 'horno', toaster: 'tostadora', sink: 'fregadero', refrigerator: 'frigorífico', book: 'libro', clock: 'reloj', vase: 'jarrón',
  scissors: 'tijeras', 'teddy bear': 'peluche', 'hair drier': 'secador', toothbrush: 'cepillo de dientes'
};

export function spanishLabel(label: string) {
  return es[label] ?? es[label.replaceAll('_', ' ')] ?? label.replaceAll('_', ' ');
}
