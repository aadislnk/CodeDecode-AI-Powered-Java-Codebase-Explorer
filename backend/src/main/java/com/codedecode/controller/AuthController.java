package com.codedecode.controller;

import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.auth.AuthResponse;
import com.codedecode.dto.auth.LoginRequest;
import com.codedecode.dto.auth.RegisterRequest;
import com.codedecode.service.AuthService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

	private final AuthService authService;

	public AuthController(AuthService authService) {
		this.authService = authService;
	}

	@PostMapping("/register")
	public ResponseEntity<ApiResponse<AuthResponse>> register(@Valid @RequestBody RegisterRequest request) {
		AuthResponse response = authService.register(request);
		return ResponseEntity.status(HttpStatus.CREATED)
				.body(ApiResponse.success("Account created successfully.", response));
	}

	@PostMapping("/login")
	public ResponseEntity<ApiResponse<AuthResponse>> login(@Valid @RequestBody LoginRequest request) {
		AuthResponse response = authService.login(request);
		return ResponseEntity.ok(ApiResponse.success("Login successful.", response));
	}

	@PostMapping("/demo")
	public ResponseEntity<ApiResponse<AuthResponse>> demoLogin() {
		AuthResponse response = authService.loginAsDemoUser();
		return ResponseEntity.ok(ApiResponse.success("Demo login successful.", response));
	}
}
