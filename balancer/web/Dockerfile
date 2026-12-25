# The showcase website: static files only. It reads the public API named in config.js
# and offers the APK that sits next to it. Nothing else depends on this container.
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html config.js logo.png JhootCall.apk /usr/share/nginx/html/
# Draws the QR code a phone scans to download the app (MIT licence).
ADD --chmod=644 https://cdnjs.cloudflare.com/ajax/libs/qrcode-generator/1.4.4/qrcode.min.js /usr/share/nginx/html/qrcode.js
