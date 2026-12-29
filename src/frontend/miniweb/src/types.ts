export interface Dato {
  nombre: string;
  valor: number | string;
  unidad?: "numero" | "ms" | "porcentaje" | "fecha" | "mes" | "puntos";
  anterior?: number | null;
}

export interface Fila extends Dato {
  detalles?: Dato[];
  icono?: string | null;
  estado?: "conseguido" | "pendiente";
  familia?: string | null;
  nivel?: number | "bronce" | "plata" | "oro" | "secreto" | null;
  clase?: "normal" | "secreto" | "ultrasecreto" | null;
  figura?: string | null;
}

export interface Serie {
  titulo: string;
  nota: string;
  filas: Fila[];
  resumen: Dato[];
}

export interface Seccion {
  titulo: string;
  series: Serie[];
}

type Personality = { nombre:string; puntos:number; color:string; descripcion:string };
export type Annual = { anio:number; desde:string; hasta:string; perfil:string; secundario?:string;
  personalidades?:Personality[]; constancia_ponderada?:number;
  intensidades?:Record<string,number|null>;
  indicadores:Record<string,number|null>; disponibles:string[];
  evidencia:{escuchas_validas:number;dias_activos:number;dias_observables:number;
    artistas?:number;artistas_recurrentes?:number;artistas_descubiertos?:number;bucles?:number;regresos_adicionales?:number;
    historial_previo_90_dias?:boolean;historial_anterior_365_dias?:boolean;escuchas_de_canciones_antiguas?:number};
  avisos:string[]; hechos:string[] };

export interface PanelMusical {
  perfiles_anuales?: Annual[] | null;
  version: 1;
  generado: string;
  desde: string;
  hasta: string;
  zona: string;
  total: number;
  perfil: string;
  secundario?: string | null;
  destacados: Dato[];
  secciones: Seccion[];
}

export interface GeneralResponse {
  rango_disponible?: { desde: string | null; hasta: string | null } | null;
  totales: {
    reproducciones: number;
    canciones_distintas: number;
    artistas_distintos: number;
    albumes_distintos: number;
    porcentaje_bucle: number;
  };
  tiempos_ms: { total: number; promedio: number; maximo: number; minimo: number };
  actividad: { dias_activos: number; media_diaria_ms: number };
  tops: {
    canciones_tiempo: Array<[string, number]>;
    canciones_reproducciones: Array<[string, number]>;
    artistas_tiempo: Array<[string, number]>;
  };
  momentos: {
    hora_mas_escuchada: number | null;
    dia_semana_mas_escuchado: string | null;
    mes_mas_activo: string | null;
    finde: number;
    entre_semana: number;
  };
  patrones: { plataformas: Array<[string, number]>; shuffle: number; skipped: number; incognito: number };
  panel?: PanelMusical | null;
  panel_estado?: { estado: "desactivado" | "ausente" | "demasiado_grande" | "contrato_invalido" | "desactualizado"; motivo: string };
}

export interface CambioTendencia {
  nombre: string;
  antes: number;
  despues: number;
  variacion: number;
}

export type MetricaTendencias = "reproducciones" | "tiempo";

export interface TendenciasResponse {
  categoria: "artistas" | "canciones" | "albumes";
  dias: 7 | 30 | 90 | 365;
  hasta: string;
  periodo_actual: { desde: string; hasta: string };
  periodo_anterior: { desde: string; hasta: string };
  cobertura: Record<string, unknown>;
  subidas: CambioTendencia[];
  bajadas: CambioTendencia[];
}
