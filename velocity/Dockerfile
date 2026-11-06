FROM golang:1.26-alpine3.24@sha256:87c65a688975c0b1d4585d204874c45ca78354670e3a5f11368c5a492303d696 AS build
WORKDIR /src/velocity
RUN apk add --no-cache git
COPY go.mod go.sum ./
RUN go mod download
COPY *.go ./
COPY sender/*.go ./sender/
RUN CGO_ENABLED=0 go build -trimpath -buildvcs=false -o /out/velocity .

FROM alpine:3.24@sha256:3f4d6b32e26703c6082839234f43769d5046b3ac7c910033911d1e71d8cd630a AS runtime
RUN apk add --no-cache ca-certificates tzdata && apk upgrade --no-cache
COPY --from=build /out/velocity /usr/bin/velocity
ENV TZ=America/Los_Angeles
RUN cp /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone
EXPOSE 25 80 81
VOLUME /logs /mail /conf
ENTRYPOINT ["/usr/bin/velocity"]
