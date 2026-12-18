package com.codedecode.dto.explorer;

import java.util.List;
import java.util.UUID;
import com.codedecode.entity.ClassMember;
import com.codedecode.entity.ClassMemberKind;

public record ClassMemberResponse(
		UUID id,
		ClassMemberKind memberKind,
		String name,
		String signature,
		String fieldType,
		String returnType,
		List<Object> parameters,
		List<String> modifiers,
		Integer startLine,
		Integer endLine) {

	public static ClassMemberResponse from(ClassMember member) {
		return new ClassMemberResponse(
				member.getId(),
				member.getMemberKind(),
				member.getName(),
				member.getSignature(),
				member.getFieldType(),
				member.getReturnType(),
				List.copyOf(member.getParameters()),
				List.of(member.getModifiers()),
				member.getStartLine(),
				member.getEndLine());
	}
}
