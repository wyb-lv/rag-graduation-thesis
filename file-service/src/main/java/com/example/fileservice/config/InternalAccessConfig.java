package com.example.fileservice.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class InternalAccessConfig implements WebMvcConfigurer {

    private final String token;
    private final GatewayIdentity identity;

    public InternalAccessConfig(@Value("${internal.token:}") String token,
                                @Value("${identity.signing-key:}") String signingKey) {
        this.token = token;
        this.identity = new GatewayIdentity(signingKey);
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new InternalAccessInterceptor(token)).addPathPatterns("/internal/**");
        registry.addInterceptor(new DocumentAccessInterceptor(identity, token)).addPathPatterns("/api/documents/**");
    }
}
