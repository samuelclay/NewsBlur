# syntax=docker/dockerfile:1.7
# docker/newsblur_deploy.Dockerfile: Static asset builder (collectstatic + terser + lightningcss).
ARG BASE_IMAGE=newsblur/newsblur_python3

# Install terser with Node 22 in a builder stage so npm and its cache stay out of the final image.
FROM node:22-slim AS terser_builder
RUN npm install -g terser --omit=dev --no-audit --no-fund \
    && npm cache clean --force

FROM ${BASE_IMAGE}
ENV DOCKERBUILD=True

COPY --from=terser_builder /usr/local/bin/node /usr/local/bin/node
COPY --from=terser_builder /usr/local/lib/node_modules/terser /usr/local/lib/node_modules/terser
RUN ln -s /usr/local/lib/node_modules/terser/bin/terser /usr/local/bin/terser

WORKDIR /srv/newsblur
CMD python manage.py collectstatic --no-input --clear -v 1 -l && \
    echo "Validating static assets..." && \
    CSS_SIZE=$(stat -c%s /srv/newsblur/static/css/common.css 2>/dev/null || echo 0) && \
    JS_SIZE=$(stat -c%s /srv/newsblur/static/js/common.js 2>/dev/null || echo 0) && \
    echo "common.css: ${CSS_SIZE} bytes, common.js: ${JS_SIZE} bytes" && \
    if [ "$CSS_SIZE" -lt 1000 ]; then echo "ERROR: common.css is empty or too small (${CSS_SIZE} bytes) - CSS compression failed"; exit 1; fi && \
    if [ "$JS_SIZE" -lt 1000 ]; then echo "ERROR: common.js is empty or too small (${JS_SIZE} bytes) - terser likely crashed"; exit 1; fi && \
    echo "Static assets validated successfully"
