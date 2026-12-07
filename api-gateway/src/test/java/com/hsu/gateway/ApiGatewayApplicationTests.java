package com.hsu.gateway;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class ApiGatewayApplicationTests {

	@Value("${local.server.port}")
	int port;

	final HttpClient http = HttpClient.newHttpClient();

	@Test
	void contextLoads() {
	}

	@Test
	void actuatorOnlyExposesMinimalHealthWithoutDetails() throws Exception {
		for (String path : new String[]{"/actuator/gateway/routes", "/actuator/info", "/actuator/metrics"}) {
			HttpResponse<String> blocked = http.send(
					HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
					HttpResponse.BodyHandlers.ofString()
			);
			assertEquals(401, blocked.statusCode(), path);
		}

		HttpResponse<String> healthRes = http.send(
				HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/actuator/health")).GET().build(),
				HttpResponse.BodyHandlers.ofString()
		);
		assertEquals(200, healthRes.statusCode());
		assertFalse(healthRes.body().contains("components"), healthRes.body());
	}

	@Test
	void corsExposesVoiceCallHeaders() throws Exception {
		HttpResponse<String> res = http.send(
				HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/actuator/health"))
						.header("Origin", "http://localhost:5173")
						.GET()
						.build(),
				HttpResponse.BodyHandlers.ofString()
		);
		String expose = res.headers().firstValue("Access-Control-Expose-Headers").orElse("");
		assertTrue(expose.contains("X-Session-Id"), expose);
		assertTrue(expose.contains("X-Call-Action"), expose);
	}

}
