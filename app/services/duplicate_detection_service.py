import re
import math
from collections import Counter
from datetime import datetime, timedelta
from app import db
from app.models import Hazard, HazardSubmission

STOP_WORDS = {
    '的', '了', '是', '在', '有', '和', '与', '或', '这', '那', '我', '你', '他',
    '她', '它', '们', '中', '上', '下', '前', '后', '左', '右', '内', '外', '为',
    '对', '于', '把', '被', '从', '到', '向', '往', '将', '已', '曾', '正', '在',
    '就', '也', '都', '还', '又', '才', '只', '很', '更', '最', '太', '及', '与',
    '和', '或', '但', '而', '如', '若', '虽', '然', '因', '为', '所', '以', '之',
    '一', '二', '三', '四', '五', '六', '七', '八', '九', '十', '个', '件', '次',
    '问题', '隐患', '安全', '检查', '发现', '存在', '需要', '应该', '必须',
    'please', 'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
    'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should',
    'may', 'might', 'must', 'shall', 'can', 'need', 'dare', 'ought', 'used', 'to',
    'of', 'in', 'for', 'on', 'with', 'at', 'by', 'from', 'as', 'into', 'through',
    'during', 'before', 'after', 'above', 'below', 'between', 'under', 'again',
    'further', 'then', 'once', 'about', 'against', 'and', 'but', 'or', 'so', 'if',
    'because', 'until', 'while', 'although', 'though', 'even', 'when', 'where',
    'why', 'how', 'all', 'each', 'few', 'more', 'most', 'other', 'some', 'such',
    'no', 'nor', 'not', 'only', 'own', 'same', 'than', 'too', 'very', 'just', 'also',
    'this', 'that', 'these', 'those', 'here', 'there', 'what', 'which', 'who', 'whom',
    'whose', 'any', 'both', 'each', 'either', 'neither', 'more', 'some', 'such'
}

class TextProcessor:
    
    @staticmethod
    def tokenize(text):
        text = text.lower()
        tokens = re.findall(r'[\u4e00-\u9fff]+|[a-zA-Z]+|[0-9]+', text)
        tokens = [t for t in tokens if t not in STOP_WORDS and len(t) > 1]
        return tokens
    
    @staticmethod
    def extract_keywords(text, top_n=20):
        tokens = TextProcessor.tokenize(text)
        word_counts = Counter(tokens)
        total = sum(word_counts.values())
        
        if total == 0:
            return []
        
        keywords = [(word, count / total) for word, count in word_counts.most_common(top_n)]
        return keywords
    
    @staticmethod
    def extract_ngrams(text, n=2):
        tokens = TextProcessor.tokenize(text)
        if len(tokens) < n:
            return []
        ngrams = []
        for i in range(len(tokens) - n + 1):
            ngrams.append(' '.join(tokens[i:i+n]))
        return ngrams

class SimilarityCalculator:
    
    @staticmethod
    def jaccard_similarity(set1, set2):
        if not set1 and not set2:
            return 1.0
        intersection = len(set1 & set2)
        union = len(set1 | set2)
        return intersection / union if union > 0 else 0.0
    
    @staticmethod
    def cosine_similarity(vec1, vec2):
        if not vec1 or not vec2:
            return 0.0
        
        all_words = set(vec1.keys()) | set(vec2.keys())
        
        dot_product = 0.0
        norm1 = 0.0
        norm2 = 0.0
        
        for word in all_words:
            v1 = vec1.get(word, 0.0)
            v2 = vec2.get(word, 0.0)
            dot_product += v1 * v2
            norm1 += v1 * v1
            norm2 += v2 * v2
        
        denominator = math.sqrt(norm1) * math.sqrt(norm2)
        return dot_product / denominator if denominator > 0 else 0.0
    
    @staticmethod
    def levenshtein_distance(s1, s2):
        if len(s1) < len(s2):
            return SimilarityCalculator.levenshtein_distance(s2, s1)
        
        if len(s2) == 0:
            return len(s1)
        
        previous_row = list(range(len(s2) + 1))
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row
        
        return previous_row[-1]
    
    @staticmethod
    def string_similarity(s1, s2):
        if not s1 or not s2:
            return 0.0
        
        distance = SimilarityCalculator.levenshtein_distance(s1.lower(), s2.lower())
        max_len = max(len(s1), len(s2))
        return 1.0 - (distance / max_len) if max_len > 0 else 0.0

class HazardFeatureExtractor:
    
    @staticmethod
    def extract_features(hazard_data):
        features = {}
        
        title = hazard_data.get('title', '')
        description = hazard_data.get('description', '')
        full_text = f"{title} {description}"
        
        features['title_tokens'] = set(TextProcessor.tokenize(title))
        features['desc_tokens'] = set(TextProcessor.tokenize(description))
        features['full_tokens'] = set(TextProcessor.tokenize(full_text))
        
        features['title_keywords'] = dict(TextProcessor.extract_keywords(title, top_n=10))
        features['desc_keywords'] = dict(TextProcessor.extract_keywords(description, top_n=15))
        
        features['title_bigrams'] = set(TextProcessor.extract_ngrams(title, n=2))
        features['desc_bigrams'] = set(TextProcessor.extract_ngrams(description, n=2))
        
        features['title_text'] = title.lower()
        features['desc_text'] = description.lower()
        
        features['category'] = hazard_data.get('category')
        features['severity_level'] = hazard_data.get('severity_level')
        features['laboratory_id'] = hazard_data.get('laboratory_id')
        features['source'] = hazard_data.get('source')
        
        return features
    
    @staticmethod
    def extract_from_hazard(hazard):
        return HazardFeatureExtractor.extract_features({
            'title': hazard.title,
            'description': hazard.description,
            'category': hazard.category,
            'severity_level': hazard.severity_level,
            'laboratory_id': hazard.laboratory_id,
            'source': hazard.source
        })
    
    @staticmethod
    def extract_from_submission(submission):
        return HazardFeatureExtractor.extract_features({
            'title': submission.title,
            'description': submission.description,
            'category': submission.category,
            'severity_level': submission.severity_level,
            'laboratory_id': submission.laboratory_id,
            'source': 'submission'
        })

class DuplicateDetectionResult:
    
    def __init__(self, is_duplicate, confidence, matches=None, details=None):
        self.is_duplicate = is_duplicate
        self.confidence = confidence
        self.matches = matches or []
        self.details = details or {}
    
    def to_dict(self):
        return {
            'is_duplicate': self.is_duplicate,
            'confidence': self.confidence,
            'matches': [m.to_dict() for m in self.matches],
            'details': self.details
        }

class DuplicateMatch:
    
    def __init__(self, hazard_id, confidence, similarity_scores, match_reason):
        self.hazard_id = hazard_id
        self.confidence = confidence
        self.similarity_scores = similarity_scores
        self.match_reason = match_reason
    
    def to_dict(self):
        return {
            'hazard_id': self.hazard_id,
            'confidence': self.confidence,
            'similarity_scores': self.similarity_scores,
            'match_reason': self.match_reason
        }

class DuplicateDetectionService:
    
    HIGH_CONFIDENCE_THRESHOLD = 0.85
    MEDIUM_CONFIDENCE_THRESHOLD = 0.65
    LOW_CONFIDENCE_THRESHOLD = 0.45
    
    WEIGHTS = {
        'title_string': 0.25,
        'title_jaccard': 0.15,
        'title_cosine': 0.10,
        'desc_jaccard': 0.10,
        'desc_cosine': 0.10,
        'full_jaccard': 0.10,
        'title_bigrams': 0.10,
        'category_match': 0.05,
        'severity_match': 0.05
    }
    
    @staticmethod
    def calculate_similarity(features1, features2):
        scores = {}
        
        scores['title_string'] = SimilarityCalculator.string_similarity(
            features1['title_text'], features2['title_text']
        )
        
        scores['title_jaccard'] = SimilarityCalculator.jaccard_similarity(
            features1['title_tokens'], features2['title_tokens']
        )
        
        scores['title_cosine'] = SimilarityCalculator.cosine_similarity(
            features1['title_keywords'], features2['title_keywords']
        )
        
        scores['desc_jaccard'] = SimilarityCalculator.jaccard_similarity(
            features1['desc_tokens'], features2['desc_tokens']
        )
        
        scores['desc_cosine'] = SimilarityCalculator.cosine_similarity(
            features1['desc_keywords'], features2['desc_keywords']
        )
        
        scores['full_jaccard'] = SimilarityCalculator.jaccard_similarity(
            features1['full_tokens'], features2['full_tokens']
        )
        
        scores['title_bigrams'] = SimilarityCalculator.jaccard_similarity(
            features1['title_bigrams'], features2['title_bigrams']
        )
        
        scores['category_match'] = 1.0 if features1['category'] == features2['category'] else 0.0
        
        severity_order = {'low': 0, 'medium': 1, 'high': 2, 'critical': 3}
        s1 = severity_order.get(features1['severity_level'], 1)
        s2 = severity_order.get(features2['severity_level'], 1)
        severity_diff = abs(s1 - s2)
        scores['severity_match'] = 1.0 - (severity_diff * 0.25)
        
        total_score = 0.0
        for key, weight in DuplicateDetectionService.WEIGHTS.items():
            total_score += scores[key] * weight
        
        return total_score, scores
    
    @staticmethod
    def generate_match_reason(scores, total_score):
        reasons = []
        
        if scores['title_string'] > 0.8:
            reasons.append('标题高度相似')
        elif scores['title_string'] > 0.6:
            reasons.append('标题较为相似')
        
        if scores['title_jaccard'] > 0.7:
            reasons.append('标题关键词高度匹配')
        
        if scores['full_jaccard'] > 0.6:
            reasons.append('内容关键词匹配度高')
        
        if scores['desc_jaccard'] > 0.5:
            reasons.append('描述内容相似')
        
        if scores['title_bigrams'] > 0.4:
            reasons.append('语义结构相似')
        
        if scores['category_match'] == 1.0:
            reasons.append('分类相同')
        
        if scores['severity_match'] > 0.75:
            reasons.append('严重程度相近')
        
        if not reasons:
            reasons.append('存在一定相似度')
        
        return '；'.join(reasons)
    
    @staticmethod
    def check_duplicates_for_submission(submission, days_back=90):
        from app.models import Hazard
        
        cutoff_date = datetime.utcnow() - timedelta(days=days_back)
        
        existing_hazards = Hazard.query.filter(
            Hazard.laboratory_id == submission.laboratory_id,
            Hazard.status.notin_(['closed', 'rejected']),
            Hazard.created_at >= cutoff_date
        ).all()
        
        if not existing_hazards:
            return DuplicateDetectionResult(
                is_duplicate=False,
                confidence=0.0,
                matches=[],
                details={'checked_count': 0}
            )
        
        new_features = HazardFeatureExtractor.extract_from_submission(submission)
        
        matches = []
        max_confidence = 0.0
        
        for hazard in existing_hazards:
            existing_features = HazardFeatureExtractor.extract_from_hazard(hazard)
            
            total_score, scores = DuplicateDetectionService.calculate_similarity(
                new_features, existing_features
            )
            
            if total_score > DuplicateDetectionService.LOW_CONFIDENCE_THRESHOLD:
                match_reason = DuplicateDetectionService.generate_match_reason(scores, total_score)
                
                match = DuplicateMatch(
                    hazard_id=hazard.id,
                    confidence=total_score,
                    similarity_scores=scores,
                    match_reason=match_reason
                )
                matches.append(match)
                
                if total_score > max_confidence:
                    max_confidence = total_score
        
        matches.sort(key=lambda x: x.confidence, reverse=True)
        
        is_definite_duplicate = any(m.confidence >= DuplicateDetectionService.HIGH_CONFIDENCE_THRESHOLD for m in matches)
        is_possible_duplicate = any(m.confidence >= DuplicateDetectionService.MEDIUM_CONFIDENCE_THRESHOLD for m in matches)
        
        result = DuplicateDetectionResult(
            is_duplicate=is_definite_duplicate or is_possible_duplicate,
            confidence=max_confidence,
            matches=matches[:10],
            details={
                'checked_count': len(existing_hazards),
                'high_confidence_matches': sum(1 for m in matches if m.confidence >= DuplicateDetectionService.HIGH_CONFIDENCE_THRESHOLD),
                'medium_confidence_matches': sum(1 for m in matches if DuplicateDetectionService.MEDIUM_CONFIDENCE_THRESHOLD <= m.confidence < DuplicateDetectionService.HIGH_CONFIDENCE_THRESHOLD),
                'low_confidence_matches': sum(1 for m in matches if m.confidence < DuplicateDetectionService.MEDIUM_CONFIDENCE_THRESHOLD),
                'thresholds': {
                    'high': DuplicateDetectionService.HIGH_CONFIDENCE_THRESHOLD,
                    'medium': DuplicateDetectionService.MEDIUM_CONFIDENCE_THRESHOLD,
                    'low': DuplicateDetectionService.LOW_CONFIDENCE_THRESHOLD
                }
            }
        )
        
        return result
    
    @staticmethod
    def check_duplicates_for_hazard(new_hazard_data, days_back=90):
        from app.models import Hazard
        
        laboratory_id = new_hazard_data.get('laboratory_id')
        cutoff_date = datetime.utcnow() - timedelta(days=days_back)
        
        existing_hazards = Hazard.query.filter(
            Hazard.laboratory_id == laboratory_id,
            Hazard.status.notin_(['closed', 'rejected']),
            Hazard.created_at >= cutoff_date
        ).all()
        
        if not existing_hazards:
            return DuplicateDetectionResult(
                is_duplicate=False,
                confidence=0.0,
                matches=[],
                details={'checked_count': 0}
            )
        
        new_features = HazardFeatureExtractor.extract_features(new_hazard_data)
        
        matches = []
        max_confidence = 0.0
        
        for hazard in existing_hazards:
            existing_features = HazardFeatureExtractor.extract_from_hazard(hazard)
            
            total_score, scores = DuplicateDetectionService.calculate_similarity(
                new_features, existing_features
            )
            
            if total_score > DuplicateDetectionService.LOW_CONFIDENCE_THRESHOLD:
                match_reason = DuplicateDetectionService.generate_match_reason(scores, total_score)
                
                match = DuplicateMatch(
                    hazard_id=hazard.id,
                    confidence=total_score,
                    similarity_scores=scores,
                    match_reason=match_reason
                )
                matches.append(match)
                
                if total_score > max_confidence:
                    max_confidence = total_score
        
        matches.sort(key=lambda x: x.confidence, reverse=True)
        
        is_definite_duplicate = any(m.confidence >= DuplicateDetectionService.HIGH_CONFIDENCE_THRESHOLD for m in matches)
        is_possible_duplicate = any(m.confidence >= DuplicateDetectionService.MEDIUM_CONFIDENCE_THRESHOLD for m in matches)
        
        result = DuplicateDetectionResult(
            is_duplicate=is_definite_duplicate or is_possible_duplicate,
            confidence=max_confidence,
            matches=matches[:10],
            details={
                'checked_count': len(existing_hazards),
                'high_confidence_matches': sum(1 for m in matches if m.confidence >= DuplicateDetectionService.HIGH_CONFIDENCE_THRESHOLD),
                'medium_confidence_matches': sum(1 for m in matches if DuplicateDetectionService.MEDIUM_CONFIDENCE_THRESHOLD <= m.confidence < DuplicateDetectionService.HIGH_CONFIDENCE_THRESHOLD),
                'low_confidence_matches': sum(1 for m in matches if m.confidence < DuplicateDetectionService.MEDIUM_CONFIDENCE_THRESHOLD)
            }
        )
        
        return result
    
    @staticmethod
    def update_submission_duplicate_status(submission):
        result = DuplicateDetectionService.check_duplicates_for_submission(submission)
        
        if result.details.get('high_confidence_matches', 0) > 0:
            submission.duplicate_check_status = 'definite_duplicate'
        elif result.details.get('medium_confidence_matches', 0) > 0:
            submission.duplicate_check_status = 'possible_duplicate'
        else:
            submission.duplicate_check_status = 'no_duplicate'
        
        submission.duplicate_check_result = f"检查完成。发现 {len(result.matches)} 个潜在重复项。最高相似度: {result.confidence:.2%}"
        
        return result
    
    @staticmethod
    def get_hazard_details_for_match(hazard_id):
        from app.models import Hazard
        
        hazard = Hazard.query.get(hazard_id)
        if not hazard:
            return None
        
        return {
            'id': hazard.id,
            'title': hazard.title,
            'description': hazard.description,
            'category': hazard.category,
            'category_name': hazard.get_category_name(),
            'severity_level': hazard.severity_level,
            'severity_name': hazard.get_severity_name(),
            'status': hazard.status,
            'status_name': hazard.get_status_name(),
            'laboratory_name': hazard.laboratory.name if hazard.laboratory else None,
            'created_at': hazard.created_at.isoformat() if hazard.created_at else None,
            'source': hazard.get_source_name()
        }
