ARG ONXC_NODE_IMAGE
ARG TESTNET_RUNTIME_IMAGE
FROM ${ONXC_NODE_IMAGE} AS upstream
FROM ${TESTNET_RUNTIME_IMAGE}
COPY --from=upstream /oenexa-node /oenexa-node
COPY node-entrypoint.sh /node-entrypoint.sh
USER 65532:65532
ENTRYPOINT ["/bin/sh", "/node-entrypoint.sh"]
