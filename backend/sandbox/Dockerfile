FROM eclipse-temurin:21-jdk
# Google's copy of Maven Central, which can refuse GitHub's servers (429). The checksum proves it's the same file.
ADD --chmod=644 --checksum=sha256:e62b96ac475dbcde8599ea905d088f65d90778f86e259b856a49fa5c4ea256ec https://maven-central.storage-download.googleapis.com/maven2/org/junit/platform/junit-platform-console-standalone/6.1.3/junit-platform-console-standalone-6.1.3.jar /opt/junit.jar
USER 1000
WORKDIR /work
