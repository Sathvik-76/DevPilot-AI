FROM eclipse-temurin:21-jdk
# Google's copy of Maven Central, which can refuse GitHub's servers (429). The checksum proves it's the same file.
ADD --chmod=644 --checksum=sha256:e62b96ac475dbcde8599ea905d088f65d90778f86e259b856a49fa5c4ea256ec https://maven-central.storage-download.googleapis.com/maven2/org/junit/platform/junit-platform-console-standalone/6.1.3/junit-platform-console-standalone-6.1.3.jar /opt/junit.jar
# JaCoCo measures which lines the tests reach: an agent that watches the run, and a tool that writes the report.
ADD --chmod=644 --checksum=sha256:37ae2f374ad77e85c59c6e5b46565226c3ac3cb460ac19de0bcb844ac2f43e33 https://maven-central.storage-download.googleapis.com/maven2/org/jacoco/org.jacoco.agent/0.8.16/org.jacoco.agent-0.8.16-runtime.jar /opt/jacocoagent.jar
ADD --chmod=644 --checksum=sha256:1f2a806225623fbd9f53d1ee0e42a6975323de0adebe01c12fc464ed147d756a https://maven-central.storage-download.googleapis.com/maven2/org/jacoco/org.jacoco.cli/0.8.16/org.jacoco.cli-0.8.16-nodeps.jar /opt/jacococli.jar
# Mockito makes stand-ins for other classes. ByteBuddy writes their code.
ADD --chmod=644 --checksum=sha256:46a226f2a021720a8fef4cf72e2a2b4029303f6306797443b1c028951305514c https://maven-central.storage-download.googleapis.com/maven2/org/mockito/mockito-core/5.25.0/mockito-core-5.25.0.jar /opt/mockito.jar
ADD --chmod=644 --checksum=sha256:982127a07ae942058e22c16e92e4f2476c42f5e1c88794b97d2de067238dae91 https://maven-central.storage-download.googleapis.com/maven2/org/mockito/mockito-junit-jupiter/5.25.0/mockito-junit-jupiter-5.25.0.jar /opt/mockito-junit.jar
ADD --chmod=644 --checksum=sha256:bb78cc9d290d13e27e86fe89fb171521516a33c9822a528c0f151bece5790276 https://maven-central.storage-download.googleapis.com/maven2/net/bytebuddy/byte-buddy/1.18.17/byte-buddy-1.18.17.jar /opt/bytebuddy.jar
USER 1000
WORKDIR /work
