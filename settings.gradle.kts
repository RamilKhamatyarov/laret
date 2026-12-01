pluginManagement {
    repositories {
        // The GraalVM native plugin is published to Maven Central and is only
        // proxied by the Gradle Plugin Portal. Resolving from Maven Central
        // first keeps plugin resolution independent of that proxy.
        mavenCentral()
        gradlePluginPortal()
    }
}

plugins { id("org.gradle.toolchains.foojay-resolver-convention") version "1.0.0" }

rootProject.name = "laret"
