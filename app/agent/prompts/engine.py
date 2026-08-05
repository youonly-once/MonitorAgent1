"""
提示词模板引擎模块。

基于 LangChain 原生 PromptTemplate 实现，支持：
- 模板与代码分离，存放在独立文件中
- 运行时动态加载，支持热更新
- 模板缓存，提升性能
- 多场景提示词管理（系统提示词、工具调用、错误处理等）

使用方式：
    from app.agent.prompts.engine import PromptTemplateEngine

    engine = PromptTemplateEngine("app/agent/prompts")
    system_prompt = engine.render("system/main.txt", {"agent_name": "IoT Agent"})
"""

import os
from typing import Dict, Optional, Any

from langchain_core.prompts import PromptTemplate


class PromptTemplateEngine:
    """
    提示词模板引擎。
    
    基于 LangChain PromptTemplate，使用 {variable} 语法进行变量替换。
    
    Attributes:
        template_dir: 模板目录路径
        cache: 模板缓存字典
    """
    
    def __init__(self, template_dir: str = "prompts"):
        """
        初始化提示词模板引擎。
        
        Args:
            template_dir: 模板目录路径，默认为 "prompts"
        """
        self.template_dir = os.path.abspath(template_dir)
        self.cache: Dict[str, PromptTemplate] = {}
        self._load_templates()
    
    def _load_templates(self) -> None:
        """
        预加载所有模板文件到缓存。
        
        扫描模板目录下所有 .txt 文件，并将其加载为 PromptTemplate。
        """
        self.cache.clear()
        if not os.path.exists(self.template_dir):
            return
        
        for root, dirs, files in os.walk(self.template_dir):
            for filename in files:
                if filename.endswith(".txt"):
                    rel_path = os.path.relpath(os.path.join(root, filename), self.template_dir)
                    template_name = rel_path.replace(os.sep, "/")
                    with open(os.path.join(root, filename), "r", encoding="utf-8") as f:
                        template_content = f.read()
                    self.cache[template_name] = PromptTemplate.from_template(template_content)

    def render(self, template_name: str, context: Optional[Dict[str, Any]] = None) -> str:
        """
        渲染指定的模板。
        
        Args:
            template_name: 模板文件名（相对于模板目录），如 "system/main.txt"
            context: 模板渲染上下文，包含变量键值对
            
        Returns:
            str: 渲染后的提示词文本
            
        Raises:
            ValueError: 模板文件不存在
        """
        if template_name not in self.cache:
            self._load_templates()
            if template_name not in self.cache:
                raise ValueError(f"Template not found: {template_name}")
        
        template = self.cache[template_name]
        return template.format(**(context or {}))
    
    def get_template_list(self) -> list:
        """
        获取所有可用模板列表。
        
        Returns:
            list: 模板文件名列表
        """
        self._load_templates()
        return sorted(self.cache.keys())


def load_prompt_template_engine(settings) -> PromptTemplateEngine:
    """
    工厂函数：从配置加载提示词模板引擎。
    
    Args:
        settings: 应用配置对象
        
    Returns:
        PromptTemplateEngine: 配置好的提示词模板引擎实例
    """
    template_dir = getattr(settings, "PROMPT_TEMPLATE_DIR", "app/prompts")
    return PromptTemplateEngine(template_dir)

def parse_policy(desc):
    if "风险: high" in desc:
        return "high"