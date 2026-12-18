package com.codedecode.service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;
import java.util.UUID;
import com.codedecode.dto.explorer.ClassDependencyDetailResponse;
import com.codedecode.dto.explorer.ClassDetailResponse;
import com.codedecode.dto.explorer.ClassMemberResponse;
import com.codedecode.dto.explorer.ClassSortField;
import com.codedecode.dto.explorer.ClassSummaryResponse;
import com.codedecode.dto.explorer.PackageTreeNodeResponse;
import com.codedecode.dto.explorer.PagedClassListResponse;
import com.codedecode.dto.explorer.RepositoryStructureResponse;
import com.codedecode.dto.explorer.SourceFileSummaryResponse;
import com.codedecode.entity.ClassDependency;
import com.codedecode.entity.ClassMember;
import com.codedecode.entity.ClassMemberKind;
import com.codedecode.entity.CodeClass;
import com.codedecode.entity.CodeClassKind;
import com.codedecode.entity.JavaPackage;
import com.codedecode.entity.SourceFile;
import com.codedecode.exception.ResourceNotFoundException;
import com.codedecode.repository.ClassDependencyRepository;
import com.codedecode.repository.ClassMemberRepository;
import com.codedecode.repository.CodeClassRepository;
import com.codedecode.repository.CodeClassRepository.SourceFileClassCount;
import com.codedecode.repository.JavaPackageRepository;
import com.codedecode.repository.SourceFileRepository;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.StringUtils;

@Service
@Transactional(readOnly = true)
public class RepositoryExplorerService {

	private final ResourceOwnershipService resourceOwnershipService;
	private final JavaPackageRepository javaPackageRepository;
	private final SourceFileRepository sourceFileRepository;
	private final CodeClassRepository codeClassRepository;
	private final ClassMemberRepository classMemberRepository;
	private final ClassDependencyRepository classDependencyRepository;

	public RepositoryExplorerService(
			ResourceOwnershipService resourceOwnershipService,
			JavaPackageRepository javaPackageRepository,
			SourceFileRepository sourceFileRepository,
			CodeClassRepository codeClassRepository,
			ClassMemberRepository classMemberRepository,
			ClassDependencyRepository classDependencyRepository) {
		this.resourceOwnershipService = resourceOwnershipService;
		this.javaPackageRepository = javaPackageRepository;
		this.sourceFileRepository = sourceFileRepository;
		this.codeClassRepository = codeClassRepository;
		this.classMemberRepository = classMemberRepository;
		this.classDependencyRepository = classDependencyRepository;
	}

	public RepositoryStructureResponse getRepositoryStructure(
			UUID repositoryId,
			String packageName,
			String pathQuery) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);

		String normalizedPackageFilter = normalizeFilter(packageName);
		String normalizedPathQuery = normalizeLower(pathQuery);

		List<JavaPackage> packages = javaPackageRepository.findByRepositoryIdOrderByPackageNameAsc(repositoryId);
		List<SourceFile> allFiles =
				sourceFileRepository.findAllByRepositoryIdWithPackageOrderByPathAsc(repositoryId);

		Map<UUID, Long> classCountsByFile = new HashMap<>();
		for (SourceFileClassCount countRow : codeClassRepository.countClassesBySourceFileId(repositoryId)) {
			classCountsByFile.put(countRow.getSourceFileId(), countRow.getClassCount());
		}

		List<SourceFileSummaryResponse> filteredFiles = new ArrayList<>();
		Map<String, Integer> directFileCounts = new HashMap<>();
		Map<String, Integer> directClassCounts = new HashMap<>();

		for (SourceFile file : allFiles) {
			String filePackageName = file.getJavaPackage() != null
					? file.getJavaPackage().getPackageName()
					: null;
			long fileClassCount = classCountsByFile.getOrDefault(file.getId(), 0L);

			if (normalizedPackageFilter != null && !normalizedPackageFilter.equals(filePackageName)) {
				continue;
			}
			if (normalizedPathQuery != null
					&& !file.getPath().toLowerCase(Locale.ROOT).contains(normalizedPathQuery)) {
				continue;
			}

			filteredFiles.add(new SourceFileSummaryResponse(
					file.getId(),
					file.getPath(),
					file.getRevision(),
					filePackageName,
					file.getSizeBytes(),
					fileClassCount));

			if (filePackageName != null) {
				directFileCounts.merge(filePackageName, 1, Integer::sum);
				directClassCounts.merge(filePackageName, (int) fileClassCount, Integer::sum);
			}
		}

		List<String> packageNamesForTree = new ArrayList<>();
		for (JavaPackage javaPackage : packages) {
			String packageNameForTree = javaPackage.getPackageName();
			if (normalizedPackageFilter != null && !normalizedPackageFilter.equals(packageNameForTree)) {
				continue;
			}
			if (normalizedPathQuery != null && !directFileCounts.containsKey(packageNameForTree)) {
				continue;
			}
			packageNamesForTree.add(packageNameForTree);
		}

		List<PackageTreeNodeResponse> packageTree = buildPackageTree(
				packageNamesForTree,
				directFileCounts,
				directClassCounts);

		long totalClasses = 0;
		for (SourceFileSummaryResponse file : filteredFiles) {
			totalClasses += file.classCount();
		}

		return new RepositoryStructureResponse(
				repositoryId,
				packageNamesForTree.size(),
				filteredFiles.size(),
				totalClasses,
				packageTree,
				filteredFiles);
	}

	public PagedClassListResponse listClasses(
			UUID repositoryId,
			String packageName,
			CodeClassKind kind,
			String query,
			int page,
			int size,
			ClassSortField sortBy,
			Sort.Direction sortDir) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);

		ClassSortField effectiveSortBy = sortBy != null ? sortBy : ClassSortField.QUALIFIED_NAME;
		Sort.Direction effectiveSortDir = sortDir != null ? sortDir : Sort.Direction.ASC;
		Sort sort = Sort.by(effectiveSortDir, effectiveSortBy.propertyName())
				.and(Sort.by(Sort.Direction.ASC, "id"));
		Pageable pageable = PageRequest.of(page, size, sort);

		String normalizedPackage = normalizeFilter(packageName);
		String normalizedQuery = normalizeLower(query);
		String queryPattern = normalizedQuery != null
				? "%" + escapeLikePattern(normalizedQuery) + "%"
				: null;

		Page<CodeClass> classPage = codeClassRepository.searchClasses(
				repositoryId,
				normalizedPackage,
				kind,
				queryPattern,
				pageable);

		List<ClassSummaryResponse> items = new ArrayList<>();
		for (CodeClass codeClass : classPage.getContent()) {
			items.add(ClassSummaryResponse.from(codeClass));
		}

		return new PagedClassListResponse(
				repositoryId,
				classPage.getNumber(),
				classPage.getSize(),
				classPage.getTotalElements(),
				classPage.getTotalPages(),
				List.copyOf(items));
	}

	public ClassDetailResponse getClassDetails(UUID repositoryId, UUID classId) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);

		CodeClass codeClass = codeClassRepository
				.findByIdAndRepositoryIdWithSourceFile(classId, repositoryId)
				.orElseThrow(() -> new ResourceNotFoundException("Class not found."));

		List<ClassMember> members =
				classMemberRepository.findAllByClassIdAndRepositoryIdOrdered(classId, repositoryId);

		List<ClassMemberResponse> methods = new ArrayList<>();
		List<ClassMemberResponse> constructors = new ArrayList<>();
		List<ClassMemberResponse> fields = new ArrayList<>();
		for (ClassMember member : members) {
			ClassMemberResponse dto = ClassMemberResponse.from(member);
			if (member.getMemberKind() == ClassMemberKind.METHOD) {
				methods.add(dto);
			} else if (member.getMemberKind() == ClassMemberKind.CONSTRUCTOR) {
				constructors.add(dto);
			} else if (member.getMemberKind() == ClassMemberKind.FIELD) {
				fields.add(dto);
			}
		}

		List<ClassDependencyDetailResponse> outgoingDependencies = new ArrayList<>();
		for (ClassDependency dependency : classDependencyRepository.findResolvedOutgoingWithTarget(repositoryId, classId)) {
			CodeClass target = dependency.getTargetClass();
			outgoingDependencies.add(new ClassDependencyDetailResponse(
					dependency.getId(),
					target.getId(),
					target.getQualifiedName(),
					target.getSimpleName(),
					target.getKind(),
					dependency.getDependencyKind()));
		}

		List<ClassDependencyDetailResponse> incomingDependencies = new ArrayList<>();
		for (ClassDependency dependency : classDependencyRepository.findResolvedIncomingWithSource(repositoryId, classId)) {
			CodeClass source = dependency.getSourceClass();
			incomingDependencies.add(new ClassDependencyDetailResponse(
					dependency.getId(),
					source.getId(),
					source.getQualifiedName(),
					source.getSimpleName(),
					source.getKind(),
					dependency.getDependencyKind()));
		}

		String packageName = codeClass.getSourceFile().getJavaPackage() != null
				? codeClass.getSourceFile().getJavaPackage().getPackageName()
				: null;

		return new ClassDetailResponse(
				codeClass.getId(),
				codeClass.getRepositoryId(),
				codeClass.getQualifiedName(),
				codeClass.getSimpleName(),
				codeClass.getKind(),
				List.of(codeClass.getModifiers()),
				codeClass.getSuperClassName(),
				packageName,
				codeClass.getSourceFileId(),
				codeClass.getSourceFile().getPath(),
				codeClass.getStartLine(),
				codeClass.getEndLine(),
				methods,
				constructors,
				fields,
				List.copyOf(outgoingDependencies),
				List.copyOf(incomingDependencies));
	}

	private static List<PackageTreeNodeResponse> buildPackageTree(
			List<String> packageNames,
			Map<String, Integer> directFileCounts,
			Map<String, Integer> directClassCounts) {
		MutablePackageNode root = new MutablePackageNode("", "");
		for (String fullPackageName : packageNames) {
			String[] segments = fullPackageName.split("\\.");
			MutablePackageNode current = root;
			StringBuilder prefix = new StringBuilder();
			int files = directFileCounts.getOrDefault(fullPackageName, 0);
			int classes = directClassCounts.getOrDefault(fullPackageName, 0);

			for (String segment : segments) {
				if (prefix.length() > 0) {
					prefix.append('.');
				}
				prefix.append(segment);
				String currentFull = prefix.toString();
				MutablePackageNode child = current.children.get(segment);
				if (child == null) {
					child = new MutablePackageNode(segment, currentFull);
					current.children.put(segment, child);
				}
				current = child;
				current.fileCount += files;
				current.classCount += classes;
			}
		}
		return root.toChildResponses();
	}

	private static String normalizeFilter(String value) {
		return StringUtils.hasText(value) ? value.trim() : null;
	}

	private static String normalizeLower(String value) {
		return StringUtils.hasText(value) ? value.trim().toLowerCase(Locale.ROOT) : null;
	}

	private static String escapeLikePattern(String value) {
		return value
				.replace("\\", "\\\\")
				.replace("%", "\\%")
				.replace("_", "\\_");
	}

	private static final class MutablePackageNode {
		private final String name;
		private final String fullPackageName;
		private final Map<String, MutablePackageNode> children = new TreeMap<>();
		private int fileCount;
		private int classCount;

		private MutablePackageNode(String name, String fullPackageName) {
			this.name = name;
			this.fullPackageName = fullPackageName;
		}

		private List<PackageTreeNodeResponse> toChildResponses() {
			List<PackageTreeNodeResponse> result = new ArrayList<>(children.size());
			for (MutablePackageNode child : children.values()) {
				result.add(new PackageTreeNodeResponse(
						child.name,
						child.fullPackageName,
						child.fileCount,
						child.classCount,
						child.toChildResponses()));
			}
			return result;
		}
	}
}
