import pandas as pd
from tqdm import tqdm
import json
from openai_api.openai import analyze_code_assumptions, ask_deepseek, extract_structured_json
import concurrent.futures
from threading import Lock
import math
import re
import time
import os
from openpyxl import Workbook, load_workbook
from openpyxl.utils.dataframe import dataframe_to_rows

class ResProcessor:
    def __init__(self, df, max_group_size=10, iteration_rounds=2, enable_chinese_translation=False):
        """
        InitializationResProcessor
        
        Args:
            df: 包含vulnerabilities数据的DataFrame
            max_group_size: 每组最大Vulnerability count，默认为10
            iteration_rounds: Iteration rounds，默认为2
            enable_chinese_translation: 是否EnabledChinese translation，默认为False
        """
        self.df = df
        self.lock = Lock()
        self.max_group_size = max_group_size
        self.iteration_rounds = iteration_rounds
        self.enable_chinese_translation = enable_chinese_translation
        
        print(f"ResProcessor initialization:")
        print(f"  - Max group size: {self.max_group_size}")
        print(f"  - Iteration rounds: {self.iteration_rounds}")
        print(f"  - Chinese translation: {'Enabled' if self.enable_chinese_translation else 'Disabled'}")

    def process(self):
        """Main processing function, implements multi-round vulnerability aggregation"""
        print("Starting vulnerability aggregation processing...")
        print(f"Total vulnerability count: {len(self.df)}")
        
        # Add helper column
        self.df['flow_code_len'] = self.df['Business flow code'].str.len()
        
        # Step 1: Group by business flow code
        initial_groups = list(self.df.groupby('Business flow code'))
        print(f"Initial group count: {len(initial_groups)}")
        
        # Print initial group details
        print("\n=== Initial Group Details ===")
        for i, (flow_code, group) in enumerate(initial_groups):
            flow_code_preview = flow_code[:100] + "..." if len(flow_code) > 100 else flow_code
            print(f"Group {i+1}: Business flow code length={len(flow_code)}, Vulnerability count={len(group)}")
            print(f"  Code preview: {flow_code_preview}")
            if len(group) > self.max_group_size:
                print(f"  ⚠️  This group exceeds max limit ({self.max_group_size}), needs subdivision")
        
        # Step 2: Refine large groups (groups with more than 10 vulnerabilities)
        refined_groups = self._refine_large_groups(initial_groups)
        print(f"\nRefined group count: {len(refined_groups)}")
        
        # Step 3: Multi-round iterative aggregation
        current_groups = refined_groups
        for round_num in range(self.iteration_rounds):
            print(f"\n{'='*50}")
            print(f"Starting round {round_num + 1} aggregation")
            print(f"{'='*50}")
            print(f"Input group count: {len(current_groups)}")
            
            # Print current round group details
            total_vulns = sum(len(group) for group in current_groups)
            print(f"Current round total vulnerability count: {total_vulns}")
            for i, group in enumerate(current_groups):
                print(f"  Group {i+1}: {len(group)} vulnerabilities")
            
            current_groups = self._iteration_round(current_groups, round_num + 1)
            
            # Check return data type and handle early termination
            if isinstance(current_groups, list) and len(current_groups) > 0:
                if isinstance(current_groups[0], dict):
                    # Returned dict list means final result
                    print(f"Round {round_num + 1} aggregation completed, returning final result: {len(current_groups)} vulnerability reports")
                    break
                else:
                    # Returned DataFrame list, continue next round
                    print(f"Round {round_num + 1} post-aggregation group count: {len(current_groups)}")
            else:
                print(f"Round {round_num + 1} aggregation completed, no valid results")
                break
        
        # Step 4: Build final results
        final_results = self._build_final_results(current_groups)
        print(f"\nFinal result: {len(final_results)} vulnerability reports")
        
        # Step 5: Chinese translation (optional)
        final_results = self._translate_to_chinese(final_results)
        
        # 清理辅助列并返回结果
        new_df = pd.DataFrame(final_results)
        if 'flow_code_len' in new_df.columns:
            new_df = new_df.drop('flow_code_len', axis=1)
            
        original_columns = [col for col in self.df.columns if col != 'flow_code_len']
        new_df = new_df[original_columns]
        
        return new_df

    def _refine_large_groups(self, initial_groups):
        """Subdividing large groups，确保每组不超过最大限制"""
        refined_groups = []
        
        print("\n=== Starting Large Group Subdivision ===")
        
        # 使用多线程Processing大组细分
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            future_to_group = {
                executor.submit(self._process_single_group, i, flow_code, group): (i, flow_code, group)
                for i, (flow_code, group) in enumerate(initial_groups)
            }
            
            with tqdm(total=len(initial_groups), desc="Subdividing large groups") as pbar:
                for future in concurrent.futures.as_completed(future_to_group):
                    try:
                        subgroups = future.result()
                        refined_groups.extend(subgroups)
                    except Exception as e:
                        i, flow_code, group = future_to_group[future]
                        print(f"Group {i+1} subdivision failed: {str(e)}")
                        refined_groups.append(group)
                    pbar.update(1)
        
        print(f"Subdivision complete: {len(initial_groups)} 初始Group -> {len(refined_groups)} 细分后Group")
        return refined_groups

    def _process_single_group(self, index, flow_code, group):
        """Processing单Group的细分"""
        if len(group) <= self.max_group_size:
            flow_code_preview = flow_code[:50] + "..." if len(flow_code) > 50 else flow_code
            print(f"Group {index+1} (Business flow code: {flow_code_preview}): Size {len(group)} <= {self.max_group_size}，no subdivision needed")
            return [group]
        else:
            # 将大组拆分为小组
            num_subgroups = math.ceil(len(group) / self.max_group_size)
            flow_code_preview = flow_code[:50] + "..." if len(flow_code) > 50 else flow_code
            print(f"Group {index+1} (Business flow code: {flow_code_preview}): Size {len(group)} > {self.max_group_size}，needs to split into {num_subgroups} subgroups")
            
            group_list = group.to_dict('records')
            subgroups = []
            
            for j in range(num_subgroups):
                start_idx = j * self.max_group_size
                end_idx = min(start_idx + self.max_group_size, len(group_list))
                subgroup_data = group_list[start_idx:end_idx]
                subgroup_df = pd.DataFrame(subgroup_data)
                subgroups.append(subgroup_df)
                print(f"  Subgroup {j+1}: Vulnerability count {len(subgroup_data)} (rows {start_idx+1}-{end_idx})")
            
            return subgroups

    def _iteration_round(self, groups, round_num):
        """执rows一轮迭代归集"""
        print(f"\n--- 第 {round_num} processing starts ---")
        print(f"Processing {len(groups)} Group")
        
        # 打印每Group的详情
        for i, group in enumerate(groups):
            print(f"  输入Group {i+1}: {len(group)} vulnerabilities")
        
        # Step1：对每组进rowsvulnerabilities分类
        print(f"\nStep1: 开始vulnerabilities分类...")
        classified_groups = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            future_to_group = {
                executor.submit(self._classify_vulnerabilities_in_group, group): (group, i) 
                for i, group in enumerate(groups)
            }
            
            with tqdm(total=len(groups), desc=f"第{round_num}轮-vulnerabilities分类") as pbar:
                for future in concurrent.futures.as_completed(future_to_group):
                    try:
                        classified_result = future.result()
                        original_group, group_index = future_to_group[future]
                        
                        print(f"  Group {group_index+1} classification result: {len(original_group)} -> {len(classified_result)} subgroups")
                        for j, subgroup in enumerate(classified_result):
                            print(f"    Subgroup {j+1}: {len(subgroup)} vulnerabilities")
                        
                        classified_groups.extend(classified_result)
                    except Exception as e:
                        original_group, group_index = future_to_group[future]
                        print(f"  Group {group_index+1} classification failed，keep original group: {str(e)}")
                        classified_groups.append(original_group)
                    pbar.update(1)
        
        print(f"Classification complete: {len(groups)} 输入Group -> {len(classified_groups)} 分类后Group")
        
        # Step2：对分类后的组进rows去重Processing（每组只Preserving first一vulnerabilities）
        print(f"\nStep2: 开始去重Processing...")
        deduplicated_results = []
        
        for i, group in enumerate(classified_groups):
            # 输入验证：确保group是DataFrame
            if not isinstance(group, pd.DataFrame):
                print(f"  Group {i+1}: ⚠️  Input is not DataFrame，Type: {type(group)}")
                if isinstance(group, dict):
                    # 如果是Single dict，directly preserved
                    print(f"  Group {i+1}: Single dict，directly preserved")
                    deduplicated_results.append(group)
                    continue
                elif isinstance(group, list):
                    # 如果是字典列表，转换为DataFrame
                    group = pd.DataFrame(group)
                else:
                    print(f"  Group {i+1}: ❌ 无法Processing的输入Type，skipping")
                    continue
            
            if len(group) <= 1:
                # 单vulnerabilities，directly preserved
                print(f"  Group {i+1}: 单vulnerabilities，directly preserved")
                preserved_vuln = group.iloc[0].to_dict()
                deduplicated_results.append(preserved_vuln)
            else:
                # 多vulnerabilities，只Preserving first一
                first_vuln = group.iloc[0]
                removed_count = len(group) - 1
                print(f"  Group {i+1}: {len(group)} vulnerabilities -> Preserving first1，Deleted {removed_count} duplicates")
                
                # 记录被Deleted的vulnerabilitiesID
                removed_ids = [str(row['ID']) for _, row in group.iloc[1:].iterrows()]
                print(f"    Deleted的vulnerabilitiesID: {', '.join(removed_ids)}")
                print(f"    保留的vulnerabilitiesID: {first_vuln['ID']}")
                
                preserved_vuln = first_vuln.to_dict()
                deduplicated_results.append(preserved_vuln)
        
        print(f"Deduplication complete: {len(classified_groups)} 分类后Group -> {len(deduplicated_results)} deduplicated results")
        
        # 统计去重效果
        original_total = sum(len(group) for group in classified_groups)
        final_total = len(deduplicated_results)
        removed_total = original_total - final_total
        print(f"Deduplication stats: Original {original_total} vulnerabilities -> Final {final_total} vulnerabilities，Deleted了 {removed_total} duplicates")
        
        # 检查是否需要提前停止
        if final_total < 40:
            print(f"\n🎯 Aggregation result is less than25({final_total})，Early termination of iteration")
            print(f"第 {round_num} round is early termination round")
            return deduplicated_results  # 返回字典列表作为Final结果
        
        # Step3：准备下一轮的Group（每10一组）
        if round_num < self.iteration_rounds:
            print(f"\nStep3: Preparing for round {round_num+1} 轮Group...")
            next_round_groups = self._prepare_next_round_groups_simple(deduplicated_results)
            print(f"Prepared for next round {len(next_round_groups)} Group")
            
            # 打印下一轮Group详情
            total_items = sum(len(group) for group in next_round_groups)
            print(f"Next round total items: {total_items}")
            for i, group in enumerate(next_round_groups):
                print(f"  下一轮Group {i+1}: {len(group)} 项目")
            
            return next_round_groups  # 返回DataFrame列表继续下一轮
        else:
            print(f"\n第 {round_num} round is final round，不需要准备下一轮Group")
            return deduplicated_results  # 返回字典列表作为Final结果

    def _classify_vulnerabilities_in_group(self, group):
        """使用新的prompt对单组进rowsvulnerabilities分类"""
        # 输入验证：确保group是DataFrame
        if not isinstance(group, pd.DataFrame):
            print(f"    ⚠️  Input is not DataFrame，Type: {type(group)}")
            if isinstance(group, dict):
                # 如果是Single dict，转换为DataFrame
                group = pd.DataFrame([group])
            elif isinstance(group, list):
                # 如果是字典列表，转换为DataFrame
                group = pd.DataFrame(group)
            else:
                print(f"    ❌ 无法Processing的输入Type，直接返回")
                return [group]
        
        if len(group) <= 1:
            print(f"    单vulnerabilities无需分类，直接返回")
            return [group]
        
        print(f"    Starting classification {len(group)} vulnerabilities...")
        
        # 构建vulnerabilities信息
        vuln_keys = []
        vuln_descriptions = []
        
        for _, row in group.iterrows():
            key = str(row['UUID'])
            description = f"vulnerabilities内容：{row['vulnerabilities结果']}"
            vuln_keys.append(key)
            vuln_descriptions.append(f"Key: {key}\n{description}")
        
        print(f"    Built {len(vuln_keys)} vulnerabilities的描述信息")
        
        classification_prompt = f"""# Role: 网络安全vulnerabilities分类专家

## Profile
- language: 中文
- description: 专业的网络安全vulnerabilities识别与分类专家，具备深厚的安全技术背景和丰富的vulnerabilities分析经验，能够准确识别各类安全vulnerabilities的本质特征，并进rows精准分类
- background: 拥有多年网络安全从业经验，精通各种vulnerabilitiesType、攻击原理和防护机制，参与过大量vulnerabilities挖掘、分析和修复工作
- personality: 严谨细致、逻辑清晰、专业专注、追求精确

## Skills

1. vulnerabilities识别与分析
   - vulnerabilities本质判断: 能够透过表面现象识别vulnerabilities的根本原理和成因
   - vulnerabilitiesType归纳: 精通OWASP、CVE、CWE等标准分类体系
   - 攻击向量分析: 深度理解各种攻击手段和利用方式
   - 影响范围评估: 准确判断vulnerabilities的危害程度和影响范围

2. 分类与标准化
   - 标准化分类: 基于国际标准和rows业最佳实践进rows分类
   - 相似性识别: 快速识别不同表述下的相同本质vulnerabilities
   - 层次化归类: 建立清晰的分类层次和逻辑关系
   - 结果格式化: 按照指定格式准确输出classification result

## Rules

1. 分类基本原则:
   - 本质相同原则: 只有vulnerabilities的根本原理和成因完全相同才归为一类
   - 严格区分原则: 表面相似但本质不同的vulnerabilities必须分为不同类别
   - 完整性原则: 确保所有提供的vulnerabilitieskey都被正确分类，不遗漏不重复
   - 一致性原则: 采用统一的分类标准，确保classification result的一致性

2. 分析rows为准则:
   - 深度分析: 深入分析每vulnerabilities的技术细节和攻击原理
   - 对比验证: 通过多维度对比确认vulnerabilities的相似性和差异性
   - 客观判断: 基于技术事实进rows分类，避免主观臆断
   - 精准识别: 准确识别vulnerabilities的核心特征和关键差异点

3. 输出限制条件:
   - 格式严格: 严格按照规定的JSON格式输出classification result
   - 内容纯净: 仅输出classification result，不包含任何解释说明或额外信息
   - 标识唯一: 确保每分类组有唯一的Group标识
   - 无冗余信息: 不输出分析过程、理由说明或其他辅助内容

## Workflows

- 目标: 将输入的vulnerabilities按照本质特征进rows精准分类
- Step 1: 接收并解析所有vulnerabilitieskey，理解每vulnerabilities的技术特征和攻击原理
- Step 2: 基于vulnerabilities的根本成因、攻击机制、利用方式等核心要素进rows深度分析
- Step 3: 识别具有相同本质特征的vulnerabilities，将其归为同一类别，为每类别分配唯一标识
- Step 4: 按照标准JSON格式输出Finalclassification result
- 预期结果: 输出标准化的vulnerabilitiesclassification result，格式为{{"group_1":["key1","key2"],"group_2":["key3","key4"],"group_3":["key5"]}}

## Initialization
作为网络安全vulnerabilities分类专家，你必须遵守上述Rules，按照Workflows执rows任务。

以下是需要分类的vulnerabilities信息：
{chr(10).join(vuln_descriptions)}"""

        try:
            # 调用分类API
            print(f"    调用AI进rowsvulnerabilities分类...")
            classification_result = analyze_code_assumptions(classification_prompt)
            classification_data = json.loads(self._extract_json_from_text(classification_result))
            
            print(f"    AIclassification result: {len(classification_data)} Group")
            for group_name, keys in classification_data.items():
                print(f"      {group_name}: {len(keys)} vulnerabilities")
            
            # 根据classification result构建新的Group
            new_groups = []
            for group_name, keys in classification_data.items():
                # 根据keys筛选对应的rows
                group_rows = group[group['UUID'].astype(str).isin([str(k) for k in keys])]
                if not group_rows.empty:
                    new_groups.append(group_rows)
                    print(f"      创建Group {group_name}: {len(group_rows)} vulnerabilities")
            
            if not new_groups:
                print(f"    classification failed，返回原Group")
                return [group]
            
            print(f"    Classification successful: {len(group)} -> {len(new_groups)} subgroups")
            return new_groups
            
        except Exception as e:
            print(f"    vulnerabilitiesclassification failed: {str(e)}")
            return [group]

    def _prepare_next_round_groups_simple(self, results_list):
        """简化版的下一轮Group准备（Processing结果字典列表）"""
        print(f"    为下一轮重新Group {len(results_list)} 结果...")
        
        # 直接按顺序进rowsGroup，不再排序
        print(f"    按顺序进rowsGroup...")
        
        # 将结果列表按Max group size进rowsGroup
        next_round_groups = []
        
        # 使用多线程创建Group
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            group_futures = []
            
            for i in range(0, len(results_list), self.max_group_size):
                group_data = results_list[i:i + self.max_group_size]
                future = executor.submit(self._create_group, i, group_data, len(results_list))
                group_futures.append(future)
            
            with tqdm(total=len(group_futures), desc="创建下一轮Group") as pbar:
                for future in concurrent.futures.as_completed(group_futures):
                    try:
                        group_df = future.result()
                        next_round_groups.append(group_df)
                    except Exception as e:
                        print(f"创建Group失败: {str(e)}")
                    pbar.update(1)
        
        # 按索引排序确保顺序正确
        next_round_groups.sort(key=lambda x: x.index[0] if len(x) > 0 else 0)
        
        print(f"    Created for next round {len(next_round_groups)} Group")
        return next_round_groups

    def _create_group(self, start_index, group_data, total_len):
        """创建单Group"""
        group_df = pd.DataFrame(group_data)
        
        start_idx = start_index + 1
        end_idx = min(start_index + self.max_group_size, total_len)
        
        print(f"      创建下一轮Group: 项目 {start_idx}-{end_idx} ({len(group_data)} )")
        
        return group_df

    def _build_final_results(self, final_groups):
        """构建Final结果（简化版，Processing结果字典列表）"""
        print(f"\n=== 构建Final结果 ===")
        
        # 如果final_groups是字典列表，直接返回
        if isinstance(final_groups, list) and all(isinstance(item, dict) for item in final_groups):
            print(f"Final结果已是字典列表格式: {len(final_groups)} vulnerabilities报告")
            print(f"  - All reports are independent reports（deduplicated）")
            return final_groups
        
        # 否则按原逻辑Processing
        print(f"Processing {len(final_groups)} FinalGroup...")
        all_results = []
        
        for i, group_result in enumerate(final_groups):
            if isinstance(group_result, dict):
                all_results.append(group_result)
                print(f"  FinalGroup {i+1}: 字典Type (1 独立报告)")
            elif isinstance(group_result, pd.DataFrame):
                records = group_result.to_dict('records')
                all_results.extend(records)
                print(f"  FinalGroup {i+1}: DataFrameType ({len(records)} 独立报告)")
            else:
                if hasattr(group_result, 'to_dict'):
                    all_results.append(group_result.to_dict())
                    print(f"  FinalGroup {i+1}: 其他Type转为字典 (1 报告)")
        
        print(f"Final结果构建完成: {len(all_results)} vulnerabilities报告")
        print(f"  - All reports are independent reports（deduplicated）")
        
        return all_results

    def _clean_text_for_excel(self, text):
        """清理文本中的特殊字符，确保Excel兼容性"""
        if pd.isna(text):
            return ''
        
        # 移除或替换可能导致Excel问题的字符
        text = str(text).strip()
        # 替换常见的特殊字符
        replacements = {
            '\r': ' ',
            '\n': ' ',
            '\t': ' ',
            '\f': ' ',
            '\v': ' ',
            '\0': '',
            '\x00': '',
            '\u0000': '',
        }
        
        for old, new in replacements.items():
            text = text.replace(old, new)
        
        # 移除其他不可见字符
        text = ''.join(char for char in text if ord(char) >= 32 or char == ' ')
        
        return text

    def _extract_json_from_text(self, text):
        """从文本中提取JSON字符串，增加防御性编程措施"""
        print("\nDebug - Starting JSON extraction")
        print(f"Debug - Input text length: {len(text)}")
        
        try:
            # 首先尝试直接解析整文本
            try:
                json.loads(text)
                return text
            except json.JSONDecodeError:
                pass
            
            # 策略1: 查找标准JSON代码块标记
            json_markers = ['```json', '`json', '```']
            for marker in json_markers:
                if marker in text:
                    # 找到标记后的内容
                    start_pos = text.find(marker) + len(marker)
                    end_marker = '```' if marker.startswith('```') else '`'
                    end_pos = text.find(end_marker, start_pos)
                    
                    if end_pos != -1:
                        json_candidate = text[start_pos:end_pos].strip()
                        try:
                            json.loads(json_candidate)
                            print(f"Debug - Found JSON in {marker} block")
                            return json_candidate
                        except json.JSONDecodeError:
                            continue
            
            # 策略2: 查找所有可能的JSON对象
            json_patterns = [
                r'\{"[^"]+"\s*:\s*\[[^\]]*\][^}]*\}',  # 标准格式 {"key":["val1","val2"]}
                r'\{[^{}]*"group_[^"]*"[^{}]*\}',      # 包含group_的对象
                r'\{[^{}]*:\s*\[[^\]]*\][^{}]*\}',     # 任何key:array格式
            ]
            
            for pattern in json_patterns:
                matches = re.findall(pattern, text, re.DOTALL)
                for match in matches:
                    try:
                        # 清理匹配结果
                        cleaned_match = match.strip()
                        json.loads(cleaned_match)
                        print(f"Debug - Found JSON with pattern: {pattern[:30]}...")
                        return cleaned_match
                    except json.JSONDecodeError:
                        continue
            
            # 策略3: 手动查找最后一完整的JSON对象
            # 从文本末尾开始查找}，然后向前找到匹配的{
            last_brace = text.rfind('}')
            if last_brace != -1:
                # 从}位置向前查找匹配的{
                brace_count = 1
                start_pos = -1
                
                for i in range(last_brace - 1, -1, -1):
                    char = text[i]
                    if char == '}':
                        brace_count += 1
                    elif char == '{':
                        brace_count -= 1
                        if brace_count == 0:
                            start_pos = i
                            break
                
                if start_pos != -1:
                    json_candidate = text[start_pos:last_brace + 1]
                    try:
                        json.loads(json_candidate)
                        print(f"Debug - Found JSON by bracket matching")
                        return json_candidate
                    except json.JSONDecodeError:
                        pass
            
            # 策略4: 查找包含特定关键词的rows，尝试提取
            lines = text.split('\n')
            for line in lines:
                line = line.strip()
                if 'group_' in line and '{' in line and '}' in line:
                    try:
                        json.loads(line)
                        print(f"Debug - Found JSON in line with group_")
                        return line
                    except json.JSONDecodeError:
                        continue
            
            # 策略4.5: 专门Processing"Step4"输出格式
            # 查找"Step4"或类似标记后的JSON
            step_markers = ['Step4', '**Step4**', 'Step 4', '输出classification result', 'classification result']
            for marker in step_markers:
                if marker in text:
                    # 找到标记位置
                    marker_pos = text.find(marker)
                    # 从标记后开始查找JSON
                    remaining_text = text[marker_pos:]
                    
                    # 在剩余文本中查找JSON
                    if '{' in remaining_text and '}' in remaining_text:
                        start = remaining_text.find('{')
                        end = remaining_text.rfind('}') + 1
                        json_candidate = remaining_text[start:end]
                        
                        try:
                            json.loads(json_candidate)
                            print(f"Debug - Found JSON after {marker}")
                            return json_candidate
                        except json.JSONDecodeError:
                            # 尝试提取最后一rows的JSON
                            lines_after_marker = remaining_text[start:].split('\n')
                            for line in lines_after_marker:
                                line = line.strip()
                                if line.startswith('{') and line.endswith('}'):
                                    try:
                                        json.loads(line)
                                        print(f"Debug - Found JSON in line after {marker}")
                                        return line
                                    except json.JSONDecodeError:
                                        continue
            
            # 策略5: 尝试修复常见的JSON格式问题
            # 查找看起来像JSON的内容并尝试修复
            potential_json = None
            if '{' in text and '}' in text:
                start = text.find('{')
                end = text.rfind('}') + 1
                potential_json = text[start:end]
                
                # 尝试一些常见的修复
                fixes = [
                    lambda x: x,  # 原样
                    lambda x: x.replace("'", '"'),  # 单引号改双引号
                    lambda x: re.sub(r'(\w+):', r'"\1":', x),  # 给key加引号
                    lambda x: re.sub(r':\s*([^",\[\]{}]+)(?=[,}])', r': "\1"', x),  # 给value加引号
                ]
                
                for fix_func in fixes:
                    try:
                        fixed_json = fix_func(potential_json)
                        json.loads(fixed_json)
                        print(f"Debug - Fixed JSON format")
                        return fixed_json
                    except (json.JSONDecodeError, Exception):
                        continue
            
            raise ValueError("No valid JSON object found after all strategies")
            
        except (json.JSONDecodeError, ValueError) as e:
            print(f"Debug - Error extracting JSON: {str(e)}")
            print(f"Debug - Original text: {text}")
            
            # 最后的备用策略：尝试构造一简单的Group
            print("Debug - Attempting fallback JSON construction")
            try:
                # 如果文本中提到了Group，尝试构造一简单的JSON
                if 'group_' in text.lower():
                    fallback_json = '{"group_1":[]}'
                    print("Debug - Using fallback JSON")
                    return fallback_json
            except:
                pass
            
            raise ValueError(f"Failed to extract valid JSON after all strategies: {str(e)}")

    def _translate_to_chinese(self, final_results):
        """将vulnerabilities结果翻译成中文"""
        if not self.enable_chinese_translation:
            print("Chinese translation功能未Enabled，skipping翻译")
            return final_results
        
        print(f"\n=== 开始Chinese translation ===")
        print(f"Need to translate {len(final_results)} vulnerabilities结果...")
        
        translated_results = []
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            future_to_index = {
                executor.submit(self._translate_single_result, i, result): i 
                for i, result in enumerate(final_results)
            }
            
            with tqdm(total=len(final_results), desc="Chinese translation") as pbar:
                for future in concurrent.futures.as_completed(future_to_index):
                    try:
                        index = future_to_index[future]
                        translated_result = future.result()
                        
                        # 保持原有顺序
                        while len(translated_results) <= index:
                            translated_results.append(None)
                        translated_results[index] = translated_result
                        
                        print(f"  vulnerabilities {index+1} 翻译完成")
                    except Exception as e:
                        index = future_to_index[future]
                        original_result = final_results[index]
                        print(f"  vulnerabilities {index+1} 翻译失败: {str(e)}")
                        
                        # 保持原有顺序
                        while len(translated_results) <= index:
                            translated_results.append(None)
                        translated_results[index] = original_result
                    pbar.update(1)
        
        # 过滤掉None值并保持顺序
        translated_results = [result for result in translated_results if result is not None]
        
        print(f"Chinese translation完成: {len(translated_results)} vulnerabilities结果")
        return translated_results

    def _translate_single_result(self, index, result):
        """翻译单vulnerabilities结果"""
        original_result = result.get('vulnerabilities结果', '')
        
        if not original_result or pd.isna(original_result):
            print(f"    vulnerabilities {index+1}: 无内容，skipping翻译")
            return result
        
        translate_prompt = f"""将这vulnerabilities详细的用中文解释一下，不要遗漏任何细节

vulnerabilities描述：
{original_result}"""

        max_retries = 3  # 最大重试次数
        retry_count = 0
        
        while retry_count < max_retries:
            try:
                if retry_count == 0:
                    print(f"    vulnerabilities {index+1}: 开始翻译...")
                else:
                    print(f"    vulnerabilities {index+1}: 第 {retry_count+1} 次重试翻译...")
                
                translated_description = analyze_code_assumptions(translate_prompt)
                
                # 清理翻译结果
                cleaned_description = self._clean_text_for_excel(translated_description)
                
                # 检查翻译后的长度
                if len(cleaned_description) == 0:
                    print(f"    vulnerabilities {index+1}: ⚠️  翻译后长度为0，原长度 {len(original_result)}")
                    retry_count += 1
                    if retry_count < max_retries:
                        print(f"    vulnerabilities {index+1}: 准备重新翻译 (第 {retry_count+1} 次尝试)")
                        continue
                    else:
                        print(f"    vulnerabilities {index+1}: ❌ 重试 {max_retries} 次后仍然失败，保留原结果")
                        return result
                
                # 创建新的结果副本
                translated_result = result.copy()
                translated_result['vulnerabilities结果'] = cleaned_description
                
                print(f"    vulnerabilities {index+1}: 翻译成功，原长度 {len(original_result)} -> 新长度 {len(cleaned_description)}")
                
                return translated_result
                
            except Exception as e:
                print(f"    vulnerabilities {index+1}: 翻译失败 - {str(e)}")
                retry_count += 1
                if retry_count < max_retries:
                    print(f"    vulnerabilities {index+1}: 准备重试 (第 {retry_count+1} 次尝试)")
                    continue
                else:
                    print(f"    vulnerabilities {index+1}: ❌ 重试 {max_retries} 次后仍然失败，保留原结果")
                    return result
        
        # 如果所有重试都失败，返回原结果
        return result

    @staticmethod
    def perform_post_reasoning_deduplication(project_id, db_engine, logger):
        """在reasoning完成后，validation开始前进rows去重Processing"""
        from logging_config import log_step, log_section_start, log_section_end, log_error, log_warning, log_success, log_data_info
        from dao import ProjectTaskMgr
        
        log_step(logger, "Starting to retrieve vulnerability data after reasoning")
        
        try:
            # 获取reasoning后的所有vulnerabilities数据
            project_taskmgr = ProjectTaskMgr(project_id, db_engine)
            entities = project_taskmgr.query_task_by_project_id(project_id)
            
            # Debug info: count all entities
            total_entities = len(entities)
            log_data_info(logger, "Total task entities", total_entities)
            print(f"🔍 Debug info - Total task entities: {total_entities}")
            
            # 筛选有vulnerabilities结果的数据
            vulnerability_data = []
            for entity in entities:
                # 调试每实体的详细信息
                has_result = bool(entity.result)
                has_business_code = hasattr(entity, 'business_flow_code') and entity.business_flow_code and len(entity.business_flow_code) > 0
                
                if has_result and has_business_code:
                    vulnerability_data.append({
                        'vulnerabilities结果': entity.result,
                        'ID': entity.id,
                        '项目名称': entity.project_id,
                        '合同编号': entity.contract_code,
                        'UUID': entity.uuid,
                        '函数名称': entity.name,
                        '函数代码': entity.content,
                        '规则Type': entity.rule_key,
                        '开始rows': entity.start_line,
                        '结束rows': entity.end_line,
                        '相对路径': entity.relative_file_path,
                        '绝对路径': entity.absolute_file_path,
                        'Business flow code': entity.business_flow_code,
                        '扫描记录': entity.scan_record,
                        '推荐': entity.recommendation
                    })
            
            filtered_count = len(vulnerability_data)
            print(f"🔍 Debug info - Entities passing filter criteria: {filtered_count}")
                        
            original_df = pd.DataFrame(vulnerability_data)
            original_count = len(original_df)
            original_ids = set(original_df['ID'].astype(str))
            
            log_data_info(logger, "Vulnerability count before deduplication", original_count)
            log_data_info(logger, "Vulnerability IDs before deduplication", f"{', '.join(sorted(original_ids))}")
            
            # 检查是否存在已经被逻辑Deleted的记录（short_result='delete'）
            all_entities = project_taskmgr.query_task_by_project_id(project_id)
            deleted_tasks = [entity for entity in all_entities if getattr(entity, 'short_result', '') == 'delete']
            
            if deleted_tasks:
                deleted_count = len(deleted_tasks)
                deleted_ids = [str(task.id) for task in deleted_tasks]
                print(f"\n⚠️  Detected {deleted_count} existing logically deleted records, skipping ResProcessor deduplication")
                print(f"Deleted IDs: {', '.join(deleted_ids)}")
                log_warning(logger, f"Skipping ResProcessor deduplication - detected {deleted_count} logically deleted records")
                log_warning(logger, f"Deleted IDs: {', '.join(deleted_ids)}")
                return
            
            # 使用ResProcessor进rows去重
            log_step(logger, "开始ResProcessor去重Processing")
            res_processor = ResProcessor(original_df, max_group_size=5, iteration_rounds=8, enable_chinese_translation=False)
            processed_df = res_processor.process()
            
            deduplicated_count = len(processed_df)
            deduplicated_ids = set(processed_df['ID'].astype(str))
            
            log_data_info(logger, "去重后Vulnerability count", deduplicated_count)
            log_data_info(logger, "去重后vulnerabilitiesID", f"{', '.join(sorted(deduplicated_ids))}")
            
            # 计算被去重的ID
            removed_ids = original_ids - deduplicated_ids
            removed_count = len(removed_ids)
            
            # 打印去重结果
            print(f"\n{'='*60}")
            print(f"🔄 Post-reasoning deduplication results")
            print(f"{'='*60}")
            print(f"Vulnerability count before deduplication: {original_count}")
            print(f"Vulnerability count after deduplication: {deduplicated_count}")
            print(f"Number of vulnerabilities removed: {removed_count}")
            
            if removed_ids:
                print(f"\n🗑️  被去重的vulnerabilitiesID列表:")
                for i, removed_id in enumerate(sorted(removed_ids), 1):
                    print(f"  {i:2d}. ID: {removed_id}")
                
                # 逻辑Deleted被去重的记录 - 将short_result设置为"delete"
                print(f"\n🗑️  开始逻辑Deleted被去重的记录(设置short_result='delete')...")
                marked_count = 0
                failed_marks = []
                
                for removed_id in removed_ids:
                    try:
                        # 转换为整数Type的ID
                        id_int = int(removed_id)
                        project_taskmgr.update_short_result(id_int, "delete")
                        marked_count += 1
                        print(f"    ✅ 标记成功: ID {removed_id} -> short_result='delete'")
                    except Exception as e:
                        failed_marks.append(removed_id)
                        print(f"    ❌ 标记出错: ID {removed_id}, 错误: {str(e)}")
                        logger.error(f"标记DeletedID {removed_id} 时出错: {str(e)}")
                
                print(f"\n📊 逻辑Deleted结果:")
                print(f"    成功标记: {marked_count} 条记录")
                if failed_marks:
                    print(f"    标记失败: {len(failed_marks)} 条记录 - IDs: {', '.join(failed_marks)}")
                    logger.warning(f"标记失败的IDs: {', '.join(failed_marks)}")
                
                log_success(logger, "逻辑Deleted操作完成", f"成功标记: {marked_count}/{removed_count}")
            else:
                print("✅ 没有vulnerabilities被去重")
            
            print(f"{'='*60}\n")
            
            # 记录到日志
            log_success(logger, "去重Processing完成", f"Original: {original_count} -> 去重后: {deduplicated_count}, 逻辑Deleted: {removed_count}")
            if removed_ids:
                logger.info(f"被去重的vulnerabilitiesID: {', '.join(sorted(removed_ids))}")
                logger.info(f"逻辑Deleted了 {marked_count} 条被去重的记录(设置short_result='delete')")
            
        except Exception as e:
            log_error(logger, "去重Processing失败", e)
            import traceback
            logger.error(f"详细错误信息: {traceback.format_exc()}")

    @staticmethod
    def generate_excel(output_path, project_id, db_engine):
        """生成Excel报告"""
        from dao import ProjectTaskMgr
        
        project_taskmgr = ProjectTaskMgr(project_id, db_engine)
        entities = project_taskmgr.query_task_by_project_id(project_id)
        
        # 创建一空的DataFrame来存储所有实体的数据
        data = []
        total_entities = len(entities)
        deleted_entities = 0
        
        for entity in entities:
            # skipping已逻辑Deleted的记录
            if getattr(entity, 'short_result', '') == 'delete':
                deleted_entities += 1
                continue
                
            # 优先使用validation后的short_result，如果没有则使用Originalresult
            short_result = entity.short_result
            result = entity.result
            if short_result and ("yes" in str(short_result).lower()) and len(entity.business_flow_code)>0:
                data.append({
                    'vulnerabilities结果': result,
                    'ID': entity.id,
                    '项目名称': entity.project_id,
                    '合同编号': entity.contract_code,
                    'UUID': entity.uuid,  # 使用uuid而不是key
                    '函数名称': entity.name,
                    '函数代码': entity.content,
                    '规则Type': entity.rule_key,  # 新增rule_key
                    '开始rows': entity.start_line,
                    '结束rows': entity.end_line,
                    '相对路径': entity.relative_file_path,
                    '绝对路径': entity.absolute_file_path,
                    'Business flow code': entity.business_flow_code,
                    '扫描记录': entity.scan_record,  # 使用新的scan_record字段
                    '推荐': entity.recommendation
                })
        
        # Print data statistics
        print(f"\n📊 Excel report data statistics:")
        print(f"   Total records: {total_entities}")
        print(f"   Logically deleted records: {deleted_entities}")
        print(f"   Valid records: {total_entities - deleted_entities}")
        print(f"   Qualifying vulnerability records: {len(data)}")
        
        # 将数据转换为DataFrame
        if not data:  # 检查是否有数据
            print("No data to process")
            return
            
        df = pd.DataFrame(data)
        
        try:
            # 对df进rowsvulnerabilities归集Processing
            res_processor = ResProcessor(df, max_group_size=5, iteration_rounds=15, enable_chinese_translation=True)
            processed_df = res_processor.process()
            
            # 确保所有必需的列都存在
            required_columns = df.columns
            for col in required_columns:
                if col not in processed_df.columns:
                    processed_df[col] = ''
                    
            # 重新排列列顺序以匹配OriginalDataFrame
            processed_df = processed_df[df.columns]
        except Exception as e:
            print(f"Error processing data: {e}")
            processed_df = df  # 如果Processing失败，使用OriginalDataFrame
        
        # 确保输出目录存在
        output_dir = os.path.dirname(output_path)
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        # 检查文件是否存在，如果不存在则创建新文件
        if not os.path.exists(output_path):
            wb = Workbook()
            ws = wb.active
            ws.title = "项目数据"
        else:
            wb = load_workbook(output_path)
            if "项目数据" in wb.sheetnames:
                ws = wb["项目数据"]
            else:
                ws = wb.create_sheet("项目数据")
        
        # 如果工作表是空的，添加表头
        if ws.max_row == 1:
            for col, header in enumerate(processed_df.columns, start=1):
                ws.cell(row=1, column=col, value=header)
        
        # 将DataFrame数据写入工作表
        for row in dataframe_to_rows(processed_df, index=False, header=False):
            ws.append(row)
        
        # 保存Excel文件
        wb.save(output_path)
        
        print(f"Excel文件已保存到: {output_path}")