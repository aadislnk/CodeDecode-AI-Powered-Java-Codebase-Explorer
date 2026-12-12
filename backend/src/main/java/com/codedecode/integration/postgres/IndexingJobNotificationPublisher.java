package com.codedecode.integration.postgres;

import java.sql.PreparedStatement;
import org.springframework.jdbc.core.ConnectionCallback;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public class IndexingJobNotificationPublisher {

	public static final String CHANNEL = "codedecode_indexing_jobs";
	private static final String NOTIFY_SQL = "SELECT pg_notify(?, ?)";

	private final JdbcTemplate jdbcTemplate;

	public IndexingJobNotificationPublisher(JdbcTemplate jdbcTemplate) {
		this.jdbcTemplate = jdbcTemplate;
	}

	public void notifyJobAvailable() {
		jdbcTemplate.execute((ConnectionCallback<Void>) connection -> {
			try (PreparedStatement statement = connection.prepareStatement(NOTIFY_SQL)) {
				statement.setString(1, CHANNEL);
				statement.setString(2, "");
				statement.execute();
			}
			return null;
		});
	}
}
