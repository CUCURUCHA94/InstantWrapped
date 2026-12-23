"""Criterio compartido para verificar álbumes con respuestas de Spotify."""

# Las consultas usan c para la canción y al para el lanzamiento local.
ALBUM_URI_SQL = """COALESCE(
    NULLIF(ps_album.respuesta #>> '{album,uri}', ''),
    'spotify:album:' || NULLIF(ps_album.respuesta #>> '{album,id}', ''))"""
ALBUM_NOMBRE_SQL = "COALESCE(NULLIF(ps_album.respuesta #>> '{album,name}', ''), al.nombre)"
ALBUM_FECHA_SQL = """COALESCE(
    NULLIF(ps_album.respuesta #>> '{album,release_date}', ''), al.fecha_lanzamiento)"""

ALBUM_SPOTIFY_JOIN_SQL = """
    JOIN cache_spotify.peticion ps_album
      ON ps_album.clave = 'track:' || split_part(c.uri_original, ':', 3)
    JOIN analisis.dim_album al ON al.spotify_uri = """ + ALBUM_URI_SQL

ALBUM_SPOTIFY_SQL = """
    c.enriquecida_api IS TRUE
    AND ps_album.tipo = 'track' AND ps_album.estado = 'ok' AND ps_album.aplicada IS TRUE
    AND c.uri_original = 'spotify:track:' || ps_album.spotify_id
    AND LOWER(BTRIM(ps_album.respuesta #>> '{album,album_type}')) = 'album'
"""
