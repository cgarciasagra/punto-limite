# Conectar Facebook e Instagram (una sola vez)

Así el sistema publica solo cuando respondés `aprobar` en el mail del video final:

- **Facebook (página Punto Límite):** el video completo con subtítulos y el Reel.
- **Instagram (@puntolimitehistoria):** el Reel, que también aparece en el feed.

YouTube lo seguís subiendo vos. Es gratis y usa la API oficial de Meta.

## 1. Crear la app de Meta (5 minutos)

1. Entrá a <https://developers.facebook.com/apps/creation/> con tu cuenta de Facebook. Si te lo pide, registrate como desarrollador; es gratis y puede pedirte confirmar el teléfono.
2. Nombre de la app: `Punto Limite Publicador`. Mail: el tuyo.
3. En **Casos de uso**, marcá **"Administrar todo en tu página"** y **"Administrar mensajes y contenido en Instagram"**. Si no aparecen, elegí **Otro → Empresa**.
4. Tocá **Crear app**. La app queda en "modo desarrollo". Para publicar en tus propias cuentas no hace falta la revisión de Meta.

## 2. Darle permisos

En el panel de la app, en **Casos de uso → Personalizar**, agregá estos permisos:
`pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `publish_video`,
`instagram_basic`, `instagram_content_publish`, `business_management`.

## 3. Generar el token

1. Abrí el **Explorador de la API Graph**: <https://developers.facebook.com/tools/explorer/>
2. Arriba a la derecha, en **App de Meta**, elegí `Punto Limite Publicador`.
3. En **Usuario o página**, elegí **Obtener token de acceso de usuario**. Marcá los permisos del paso 2 y tocá **Generate Access Token**.
4. En la ventana de Facebook, elegí la página **Punto Límite** y la cuenta **@puntolimitehistoria**, y aceptá.

## 4. Hacerlo de larga duración (60 días)

1. Copiá el token, abrí el **Depurador de tokens** (<https://developers.facebook.com/tools/debug/accesstoken/>), pegalo y tocá **Depurar**.
2. Abajo, tocá **Extender token de acceso** y copiá el token nuevo que aparece.

## 5. Guardarlo en GitHub

1. Entrá a <https://github.com/cgarciasagra/punto-limite/settings/secrets/actions/new>
2. Name: `META_USER_TOKEN`. Secret: pegá el token largo. Tocá **Add secret**.

## 6. Probar sin publicar nada

En **Actions → Publicar en Facebook e Instagram → Run workflow**, escribí cualquier texto en *tag*, marcá **Solo comprobar** y corrélo. Si sale bien, en el registro vas a ver la página, el Instagram vinculado y los días que le quedan al token.

## Cada 2 meses

El token dura 60 días. Diez días antes de que venza te llega un mail ("🔑 Renovar conexión"): repetí los pasos 3 a 5. Son 2 minutos.
