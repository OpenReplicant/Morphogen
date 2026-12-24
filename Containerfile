# Morphogen in one image: the system layer (system/, a release with its own Erlang), which runs and watches a system, and the kit
# (morphogen/, Python), whose `morphogen maintain` it runs on a timer. docs/run.md says what to give it.
#
#     podman build -t morphogen --build-arg COMMIT="$(git rev-parse HEAD)" .
#
# A system that only runs and watches, with `maintain` elsewhere or not at all, needs no kit, git, gh or Python next to its keys:
# `--target system` builds the system layer alone.
#
# Who has the ideas (`author:` in morphogen.local.yaml) is not in it. An image on top of this one adds that, such as Claude Code
# from Anthropic's own packages (https://code.claude.com/docs/en/setup), with CLAUDE_CODE_OAUTH_TOKEN named in `maintain: [env: ...]`:
#
#     FROM morphogen
#     USER root
#     RUN wget -qO /etc/apk/keys/claude-code.rsa.pub https://downloads.claude.ai/keys/claude-code.rsa.pub \
#      && echo https://downloads.claude.ai/claude-code/apk/stable >> /etc/apk/repositories && apk add --no-cache bash claude-code
#     USER morphogen
#
# What a trial runs here (compilers, a test runner) is added in the same way.

FROM docker.io/library/elixir:1.18.4-otp-27-alpine@sha256:dcb48d7210897f6453584f050147459417276359fa9c366dae0fbc212e5a862b AS build
ENV MIX_ENV=prod LANG=C.UTF-8
RUN apk add --no-cache git
WORKDIR /src/system
COPY system/mix.exs system/mix.lock ./
RUN mix deps.get --check-locked
COPY system ./
RUN mix release --path /morphogen

# the system layer alone (--target system): the release and the libraries it needs
FROM docker.io/library/alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f AS system
RUN apk add --no-cache libstdc++ ncurses-libs openssl
COPY --from=build /morphogen /morphogen
ENV LANG=C.UTF-8 RELEASE_DISTRIBUTION=none RELEASE_TMP=/tmp
CMD ["/morphogen/bin/morphogen", "start"]

# the kit as in a checkout, since it looks for its schemas beside itself, with the packages that uv.lock names
FROM docker.io/library/alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f AS kit
RUN apk add --no-cache python3 uv
WORKDIR /kit
COPY pyproject.toml uv.lock LICENSE NOTICE ./
COPY morphogen ./morphogen
COPY schemas ./schemas
COPY skills/research-loop/research-site.yml ./skills/research-loop/
RUN uv sync --frozen --no-dev --no-cache --python /usr/bin/python3
# which Morphogen this is: a trial that runs elsewhere takes the same one (MORPHOGEN)
ARG COMMIT=
RUN [ -z "$COMMIT" ] || echo "$COMMIT" > COMMIT

FROM system
# what `maintain` calls; and tini, as something has to take note of the processes that a step leaves behind
RUN apk add --no-cache python3 git github-cli tini \
 && adduser -D -u 1000 -h /state morphogen
# git signs in as gh does, by GH_TOKEN; the system's checkout may belong to somebody else; a name in its own settings goes first
RUN git config --system credential.https://github.com.helper '!gh auth git-credential' \
 && git config --system safe.directory /system \
 && git config --system user.name Morphogen && git config --system user.email morphogen@localhost
COPY --from=kit /kit /kit
ENV PATH=/kit/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin PYTHONDONTWRITEBYTECODE=1 \
    MORPHOGEN_CONFIG=/config/system.exs MORPHOGEN_LOCAL=/config/morphogen.local.yaml
USER morphogen
WORKDIR /state
ENTRYPOINT ["/sbin/tini", "--"]
CMD ["/morphogen/bin/morphogen", "start"]
