FROM maven:3.9.9-eclipse-temurin-21 AS build
WORKDIR /src
COPY apps/payment/pom.xml ./
RUN mvn -B -q dependency:go-offline
COPY apps/payment/src ./src
RUN mvn -B -q package

FROM eclipse-temurin:21-jre-jammy
RUN groupadd --gid 65532 payment && useradd --uid 65532 --gid payment --no-create-home payment
WORKDIR /app
COPY --from=build --chown=65532:65532 /src/target/payment.jar /app/payment.jar
USER 65532:65532
EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=5s CMD ["java", "-jar", "/app/payment.jar", "healthcheck"]
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=70", "-Dsun.net.httpserver.maxReqTime=25", "-Dsun.net.httpserver.maxRspTime=25", "-jar", "/app/payment.jar"]
