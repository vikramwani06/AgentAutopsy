import streamlit as st
import httpx
import json
from datetime import datetime
import zipfile
import io
import base64
import markdown
import tempfile
import os
from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY

# Configure page
st.set_page_config(
    page_title="Agent Autopsy",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for better styling
st.markdown("""
<style>
    /* Main theme improvements */
    .main-header {
        font-size: 2.5rem;
        font-weight: 700;
        color: #1f2937;
        margin-bottom: 2rem;
        text-align: center;
    }
    
    .metric-card {
        background: white;
        padding: 1rem;
        border-radius: 0.5rem;
        color: #1f2937;
        text-align: center;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
        transition: all 0.2s ease;
        border: 1px solid #e5e7eb;
        position: relative;
        overflow: hidden;
    }
    
    .metric-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05);
    }
    
    .metric-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 4px;
        background: linear-gradient(90deg, #3b82f6, #8b5cf6);
    }
    
    .status-pass::before {
        background: linear-gradient(90deg, #10b981, #059669);
    }
    
    .status-fail::before {
        background: linear-gradient(90deg, #ef4444, #dc2626);
    }
    
    .severity-critical::before {
        background: linear-gradient(90deg, #dc2626, #991b1b);
    }
    
    .severity-high::before {
        background: linear-gradient(90deg, #f59e0b, #d97706);
    }
    
    .severity-medium::before {
        background: linear-gradient(90deg, #3b82f6, #2563eb);
    }
    
    .severity-low::before {
        background: linear-gradient(90deg, #8b5cf6, #7c3aed);
    }
    
        
    .sidebar-header {
        background: linear-gradient(135deg, #1f2937 0%, #374151 100%);
        color: white;
        padding: 1.5rem;
        border-radius: 0.5rem;
        margin-bottom: 1rem;
        text-align: center;
    }
    
    .download-button {
        background: white;
        color: #374151;
        padding: 0.75rem 1.25rem;
        border: 1px solid #d1d5db;
        border-radius: 0.5rem;
        font-weight: 500;
        cursor: pointer;
        transition: all 0.2s ease;
        text-decoration: none;
        display: inline-flex;
        align-items: center;
        gap: 0.5rem;
        box-shadow: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
    }
    
    .download-button:hover {
        background: #f9fafb;
        border-color: #9ca3af;
        transform: translateY(-1px);
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
    }
    
    .download-button::before {
        content: '⬇';
        font-size: 1.2rem;
        margin-right: 0.25rem;
    }
    
    /* Streamlit specific overrides */
    .stButton > button {
        background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%);
        color: white;
        border: none;
        border-radius: 0.5rem;
        font-weight: 600;
        padding: 0.75rem 1.5rem;
        transition: all 0.2s ease;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
    }
    
    .stButton > button:hover {
        background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%);
        transform: translateY(-1px);
        box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05);
    }
    
    /* Improve expander styling */
    .streamlit-expanderHeader {
        background-color: #f9fafb;
        border: 1px solid #e5e7eb;
        border-radius: 0.5rem;
        padding: 0.75rem 1rem;
        font-weight: 600;
    }
    
    .streamlit-expanderContent {
        border: 1px solid #e5e7eb;
        border-top: none;
        border-radius: 0 0 0.5rem 0.5rem;
        padding: 1rem;
        background-color: #fafafa;
    }
    
    /* Tab styling */
    .stTabs [data-baseweb="tab-list"] {
        background-color: #f9fafb;
        border: 1px solid #e5e7eb;
        border-radius: 0.5rem;
        padding: 0.25rem;
    }
    
    .stTabs [data-baseweb="tab"] {
        border-radius: 0.375rem;
        padding: 0.5rem 1rem;
        font-weight: 500;
    }
    
    .stTextArea > div > div {
        border-radius: 0.5rem;
        border: 2px solid #e5e7eb;
    }
    
    .stSelectbox > div > div {
        border-radius: 0.5rem;
        border: 2px solid #e5e7eb;
    }
    
    .stExpander {
        border: 1px solid #e5e7eb;
        border-radius: 0.5rem;
        margin: 0.5rem 0;
    }
</style>
""", unsafe_allow_html=True)

# Configuration
API_BASE = "http://127.0.0.1:8000"

def get_available_sample_traces():
    """Return hardcoded sample traces for demonstration"""
    return [
        {
            "trace_id": "7ac530db0f09dd7bb0f4cff9ce0165d5",
            "status": "Failed",
            "description": "Detected issues - False terminal success with empty output"
        },
        {
            "trace_id": "a953ab066e2f9b4c40911c35b9b18bbc",
            "status": "Passed", 
            "description": "No issues detected - Correct execution"
        }
    ]

def fetch_autopsy(trace_id: str, provider: str = "langfuse") -> dict:
    """Fetch autopsy data from the API"""
    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                f"{API_BASE}/api/v1/autopsy",
                json={"trace_id": trace_id, "provider": provider}
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as e:
        st.error(f"Failed to fetch autopsy: {e}")
        return None
    except Exception as e:
        st.error(f"Error connecting to API: {e}")
        return None

def get_report_content_from_api(autopsy_data: dict) -> str:
    """Extract report content from API response"""
    try:
        result_data = autopsy_data.get("result", {})
        report_data = autopsy_data.get("report", {})
        
        if not result_data and not report_data:
            return None
        
        # Build markdown report from API response
        report_sections = []
    
    # Add header with basic info
        trace_id = result_data.get("trace_id", "Unknown")
        status = result_data.get("status", "unknown")
        severity = result_data.get("overall_severity", "unknown")
        confidence = result_data.get("confidence", 0)
        
        status_icon = "✅" if status == "pass" else "❌"
        severity_icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(severity, "⚪")
        
        report_sections.append(f"# ExitZero Autopsy Report")
        report_sections.append(f"\n**Trace ID:** `{trace_id}`")
        report_sections.append(f"**Status:** {status_icon} {status.upper()}")
        report_sections.append(f"**Severity:** {severity_icon} {severity.upper()}")
        report_sections.append(f"**Confidence:** {confidence * 100:.0f}%")
        
        # Add summary from report
        summary = report_data.get("summary", "")
        if summary:
            report_sections.append(f"\n## 📋 Executive Summary\n\n{summary}")
        
        # Add detected failures
        primary_failures = result_data.get("primary_failures", [])
        if primary_failures:
            report_sections.append(f"\n## 🚨 Primary Failures")
            for i, failure in enumerate(primary_failures, 1):
                failure_type = failure.get("failure_type", "Unknown")
                failure_severity = failure.get("severity", "unknown")
                failure_desc = failure.get("description", "No description")
                failure_confidence = failure.get("confidence", 0)
                
                severity_badge = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(failure_severity, "⚪")
                
                report_sections.append(f"\n### {i}. {failure_type} - {severity_badge} {failure_severity.upper()}")
                report_sections.append(f"**Confidence:** {failure_confidence * 100:.0f}%")
                report_sections.append(f"**Description:** {failure_desc}")
                
                # Add evidence if available
                evidence = failure.get("evidence", [])
                if evidence:
                    report_sections.append(f"**Evidence:**")
                    if isinstance(evidence, dict):
                        for key, value in evidence.items():
                            report_sections.append(f"- **{key}:** {value}")
                    elif isinstance(evidence, list):
                        for item in evidence:
                            report_sections.append(f"- {item}")
                    else:
                        report_sections.append(f"- {evidence}")
        
        # Add secondary failures
        secondary_failures = result_data.get("secondary_failures", [])
        if secondary_failures:
            report_sections.append(f"\n## ⚠️ Secondary Failures")
            for i, failure in enumerate(secondary_failures, 1):
                failure_type = failure.get("failure_type", "Unknown")
                failure_severity = failure.get("severity", "unknown")
                failure_desc = failure.get("description", "No description")
                
                severity_badge = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(failure_severity, "⚪")
                
                report_sections.append(f"\n### {i}. {failure_type} - {severity_badge} {failure_severity.upper()}")
                report_sections.append(f"**Description:** {failure_desc}")
        
        # Add detailed explanations from report
        primary_explanation = report_data.get("primary_failure_explanation", "")
        if primary_explanation:
            report_sections.append(f"\n## 📊 Detailed Analysis\n\n{primary_explanation}")
        
        secondary_explanation = report_data.get("secondary_failure_explanations", "")
        if secondary_explanation:
            report_sections.append(f"\n## 📈 Additional Findings\n\n{secondary_explanation}")
        
        # Add root cause analysis
        root_cause = report_data.get("root_cause_analysis", "")
        if root_cause:
            report_sections.append(f"\n## 🔍 Root Cause Analysis\n\n{root_cause}")
        
        # Add suggested fixes
        fixes = report_data.get("suggested_fixes", "")
        if fixes:
            report_sections.append(f"\n## 🛠️ Recommended Actions\n\n{fixes}")
    
    # Add execution details
        total_spans = result_data.get("total_spans_analyzed", 0)
        detectors_run = result_data.get("detectors_run", [])
        
        report_sections.append(f"\n## 📈 Execution Details")
        report_sections.append(f"**Spans Analyzed:** {total_spans}")
        report_sections.append(f"**Detectors Run:** {', '.join(detectors_run) if detectors_run else 'None'}")
        
        # Add LLM explanation if available
        llm_explanation = autopsy_data.get("llm_explanation")
        if llm_explanation:
            report_sections.append(f"\n## 🤖 AI Explanation\n\n{llm_explanation}")
        
        return "\n".join(report_sections) if report_sections else None
        
    except Exception as e:
        # Fallback to basic report if there's an error
        return f"# Error Generating Report\n\nAn error occurred while generating the report: {str(e)}"


def markdown_to_pdf_html(markdown_content: str) -> str:
    """Convert markdown to HTML with styling for PDF"""
    # Convert markdown to HTML
    html_content = markdown.markdown(markdown_content, extensions=['tables', 'fenced_code'])
    
    # Add CSS styling for PDF
    pdf_css = """
    <style>
        @page {
            size: A4;
            margin: 2cm;
        }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            font-size: 11pt;
            line-height: 1.6;
            color: #333;
            margin: 0;
            padding: 0;
        }
        h1, h2, h3, h4, h5, h6 {
            color: #1f2937;
            margin-top: 1.5em;
            margin-bottom: 0.8em;
            font-weight: 600;
        }
        h1 {
            font-size: 24pt;
            text-align: center;
            border-bottom: 2px solid #3b82f6;
            padding-bottom: 0.5em;
            margin-bottom: 1em;
        }
        h2 {
            font-size: 18pt;
            border-bottom: 1px solid #e5e7eb;
            padding-bottom: 0.3em;
        }
        h3 {
            font-size: 14pt;
        }
        table {
            width: 100%;
            border-collapse: collapse;
            margin: 1em 0;
        }
        th, td {
            border: 1px solid #d1d5db;
            padding: 8px 12px;
            text-align: left;
        }
        th {
            background-color: #f3f4f6;
            font-weight: 600;
        }
        code {
            background-color: #f3f4f6;
            padding: 2px 4px;
            border-radius: 3px;
            font-family: 'Courier New', monospace;
            font-size: 10pt;
        }
        pre {
            background-color: #f9fafb;
            border: 1px solid #e5e7eb;
            padding: 1em;
            border-radius: 4px;
            overflow-x: auto;
            font-size: 9pt;
        }
        blockquote {
            border-left: 4px solid #3b82f6;
            margin: 1em 0;
            padding-left: 1em;
            color: #6b7280;
            font-style: italic;
        }
        .metadata {
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            padding: 1em;
            border-radius: 4px;
            margin: 1em 0;
        }
        .severity-critical { color: #dc2626; font-weight: bold; }
        .severity-high { color: #f59e0b; font-weight: bold; }
        .severity-medium { color: #3b82f6; font-weight: bold; }
        .severity-low { color: #8b5cf6; font-weight: bold; }
        .status-pass { color: #10b981; font-weight: bold; }
        .status-fail { color: #ef4444; font-weight: bold; }
    </style>
    """
    
    # Create complete HTML document
    full_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>Agent Autopsy Report</title>
        {pdf_css}
    </head>
    <body>
        {html_content}
    </body>
    </html>
    """
    
    return full_html

def create_pdf_from_markdown(markdown_content: str, trace_id: str) -> bytes:
    """Convert markdown content to PDF using ReportLab"""
    try:
        # Create PDF buffer
        pdf_buffer = io.BytesIO()
        doc = SimpleDocTemplate(pdf_buffer, pagesize=A4, rightMargin=72, leftMargin=72, topMargin=72, bottomMargin=18)
        
        # Get styles
        styles = getSampleStyleSheet()
        
        # Create custom styles
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            spaceAfter=30,
            alignment=TA_CENTER,
            textColor=HexColor('#1f2937')
        )
        
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=16,
            spaceAfter=12,
            spaceBefore=20,
            textColor=HexColor('#374151')
        )
        
        body_style = ParagraphStyle(
            'CustomBody',
            parent=styles['Normal'],
            fontSize=11,
            spaceAfter=12,
            leading=16,
            textColor=HexColor('#4b5563')
        )
        
        # Build PDF content
        story = []
        
        # Add title
        story.append(Paragraph("Agent Autopsy Report", title_style))
        story.append(Spacer(1, 12))
        story.append(Paragraph(f"Trace ID: {trace_id}", heading_style))
        story.append(Spacer(1, 20))
        
        # Process markdown content
        lines = markdown_content.split('\n')
        current_section = []
        code_block = False
        
        for line in lines:
            line = line.rstrip()
            
            # Handle code blocks
            if line.startswith('```'):
                if code_block:
                    # End code block - add as preformatted text
                    if current_section:
                        code_text = '\n'.join(current_section)
                        # Add code block with monospace font
                        code_style = ParagraphStyle(
                            'Code',
                            parent=styles['Normal'],
                            fontSize=9,
                            fontName='Courier',
                            leftIndent=20,
                            rightIndent=20,
                            backColor=HexColor('#f3f4f6'),
                            borderColor=HexColor('#d1d5db'),
                            borderWidth=1,
                            spaceAfter=12,
                            spaceBefore=12
                        )
                        story.append(Paragraph(code_text, code_style))
                    current_section = []
                    code_block = False
                else:
                    # Start code block
                    code_block = True
                continue
            
            if code_block:
                current_section.append(line)
                continue
            
            # Handle headers
            if line.startswith('# '):
                if current_section:
                    story.append(Paragraph(' '.join(current_section), body_style))
                    current_section = []
                story.append(Paragraph(line[2:], heading_style))
            elif line.startswith('## '):
                if current_section:
                    story.append(Paragraph(' '.join(current_section), body_style))
                    current_section = []
                story.append(Paragraph(line[3:], heading_style))
            elif line.startswith('### '):
                if current_section:
                    story.append(Paragraph(' '.join(current_section), body_style))
                    current_section = []
                story.append(Paragraph(line[4:], heading_style))
            # Handle horizontal rules
            elif line.strip() == '---':
                if current_section:
                    story.append(Paragraph(' '.join(current_section), body_style))
                    current_section = []
                story.append(Spacer(1, 20))
            # Handle empty lines
            elif not line.strip():
                if current_section:
                    story.append(Paragraph(' '.join(current_section), body_style))
                    current_section = []
                story.append(Spacer(1, 6))
            # Regular text
            else:
                # Clean up markdown formatting
                clean_line = line.replace('**', '').replace('*', '').replace('`', '')
                current_section.append(clean_line)
        
        # Add any remaining content
        if current_section:
            story.append(Paragraph(' '.join(current_section), body_style))
        
        # Build PDF
        doc.build(story)
        
        pdf_buffer.seek(0)
        return pdf_buffer.getvalue()
    except Exception as e:
        st.error(f"Error generating PDF: {e}")
        return None


def display_autopsy_summary(autopsy_data: dict, trace_id: str):
    """Display a summary of the autopsy results with enhanced styling"""
    # Extract data from the nested result structure
    result_data = autopsy_data.get("result", {})
    status = result_data.get("status", "unknown")
    severity = result_data.get("overall_severity", "unknown")
    confidence = result_data.get("confidence", 0)
    
    # Create styled metric cards
    col1, col2, col3 = st.columns(3)
    
    with col1:
        status_class = "status-pass" if status == "pass" else "status-fail"
        status_icon = "✓" if status == "pass" else "✗"
        st.markdown(f"""
        <div class="metric-card {status_class}">
            <div style="font-size: 1.5rem; margin-bottom: 0.25rem;">{status_icon}</div>
            <div style="font-size: 0.75rem; font-weight: 500; color: #6b7280; text-transform: uppercase; letter-spacing: 0.05em;">Status</div>
            <div style="font-size: 1.25rem; font-weight: 700; margin-top: 0.125rem;">{status.upper()}</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        severity_class = f"severity-{severity}" if severity in ["critical", "high", "medium", "low"] else "severity-medium"
        severity_icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(severity, "⚪")
        st.markdown(f"""
        <div class="metric-card {severity_class}">
            <div style="font-size: 1.5rem; margin-bottom: 0.25rem;">{severity_icon}</div>
            <div style="font-size: 0.75rem; font-weight: 500; color: #6b7280; text-transform: uppercase; letter-spacing: 0.05em;">Severity</div>
            <div style="font-size: 1.25rem; font-weight: 700; margin-top: 0.125rem;">{severity.upper()}</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        confidence_icon = "📊" if confidence > 0.8 else "📈" if confidence > 0.5 else "📉"
        st.markdown(f"""
        <div class="metric-card">
            <div style="font-size: 1.5rem; margin-bottom: 0.25rem;">{confidence_icon}</div>
            <div style="font-size: 0.75rem; font-weight: 500; color: #6b7280; text-transform: uppercase; letter-spacing: 0.05em;">Confidence</div>
            <div style="font-size: 1.25rem; font-weight: 700; margin-top: 0.125rem;">{confidence * 100:.0f}%</div>
        </div>
        """, unsafe_allow_html=True)
    
    
def display_report_content(report_content: str, trace_id: str):
    """Display the full markdown report with enhanced download options"""
    st.markdown("---")
    
    # Create columns for report and download dropdown
    col1, col2 = st.columns([4, 1])
    
    with col1:
        st.markdown(report_content)
    
    with col2:
        
        # Generate PDF and create download link
        pdf_content = create_pdf_from_markdown(report_content, trace_id)
        if pdf_content:
            b64_pdf = base64.b64encode(pdf_content).decode()
            href = f'<a href="data:application/pdf;base64,{b64_pdf}" download="{trace_id}_exitzero_report.pdf" class="download-button">Download Report</a>'
            st.markdown(href, unsafe_allow_html=True)
        else:
            st.error("PDF generation failed")

def main():
    # Enhanced header with styling
    st.markdown('<h1 class="main-header">🔍 ExitZero</h1>', unsafe_allow_html=True)
    st.markdown(
        '<div style="text-align: center; color: #6b7280; margin-bottom: 2rem;">'
        'Detect silent failures in agent workflows'
        '</div>', 
        unsafe_allow_html=True
    )
    
    # Sidebar for input with enhanced styling
    with st.sidebar:
        st.markdown('<div class="sidebar-header"><h3>📊 ExitZero</h3></div>', unsafe_allow_html=True)
        
        # Trace ID input - single trace at a time
        trace_id_input = st.text_input(
            "Trace ID",
            placeholder="Enter a trace ID",
            help="Enter trace ID",
            max_chars=100
        )
        
        # Provider selection
        provider = st.selectbox(
            "Provider",
            ["langfuse", "other"],
            index=0,
            help="Select the trace provider"
        )
        
        # Process button with enhanced styling
        process_button = st.button("🚀 Analyze Trace", type="primary", use_container_width=True)
    
    # Main content area
    if process_button and trace_id_input:
        # Clean and validate trace ID
        trace_id = trace_id_input.strip()
        
        if not trace_id:
            st.error("Please enter a trace ID")
            return
        

        # Fetch autopsy data
        autopsy_data = fetch_autopsy(trace_id, provider)
        
        if autopsy_data:
            # Display summary
            display_autopsy_summary(autopsy_data, trace_id)
            
            # Get and display the report from API response
            report_content = get_report_content_from_api(autopsy_data)
            if report_content:
                display_report_content(report_content, trace_id)
            else:
                st.warning("No report content available in API response.")
                
                # Show available data for debugging
                st.markdown("---")
                st.markdown("### � Available Data")
                st.json(autopsy_data)
        else:
            st.error(f"Failed to fetch autopsy for trace ID: `{trace_id}`")
            
            # Offer troubleshooting tips
            st.markdown("---")
            st.markdown("### 🔧 Troubleshooting")
            st.markdown("""
            **Common issues:**
            - **API Server**: Ensure Agent Autopsy API is running on `http://127.0.0.1:8000`
            - **Trace ID**: Verify the trace ID exists in Langfuse
            - **Reports**: Run `python test_autopsy.py` to generate reports
            
            **Sample trace IDs for testing:**
            """)
            
            # Get dynamic sample traces
            sample_traces = get_available_sample_traces()
            if sample_traces:
                for trace in sample_traces:
                    st.markdown(f"- `{trace['trace_id']}` ({trace['status']} - {trace['description']})")
            else:
                st.markdown("- No sample traces available in reports directory")
                st.markdown("- Generate traces first to see samples here")
    
    else:
        # Simple homescreen with new content
        homescreen_content = (
            "## 🔍 What is ExitZero?\n\n"
            "ExitZero diagnoses why AI agent workflows fail - even when they appear successful.\n\n"
            "It analyzes execution traces to pinpoint where correctness stopped being enforced, uncovering silent failures, false success states, and structural gaps in multi-agent workflows.\n"
            "Every finding is backed by trace-derived evidence and presented as a concise, actionable report.\n\n"
            "### 🎯 What ExitZero Detects\n\n"
            "**Silent & Structural Failures**\n\n"
            "- False terminal success (successful runs with invalid or empty output)\n"
            "- Missing validation between agent handoffs\n"
            "- Execution paths where errors never surfaced\n\n"
            "**Trace-Derived Diagnosis**\n\n"
            "- Analyzes execution spans, decisions, and terminal states\n"
            "- Identifies the exact boundary where correctness broke\n"
            "- Assigns severity and confidence based on observed evidence\n\n"
            "**Actionable Outcomes**\n\n"
            "- Clear root-cause explanations (not just symptoms)\n"
            "- Concrete prevention invariants and detection signals\n"
            "- Reports designed for engineers, not dashboards\n\n"
            "### 📄 What You Get\n\n"
            "- **Concise Autopsy Report** with a clear failure boundary\n"
            "- **Status, Severity & Confidence** at a glance\n"
            "- **Primary Failure Classification** with evidence\n"
            "- **Actionable Prevention & Detection** guidance\n"
            "- **Exportable Markdown / PDF** for sharing and postmortems\n\n"
            "### 🚀 How to Get Started\n\n"
            "1. **Enter a Trace ID** in the sidebar\n"
            "2. **Select your Provider** (default: Langfuse)\n"
            "3. **Click Generate ExitZero Report**\n\n"
            "ExitZero will fetch the trace, analyze execution behavior, and present a structured diagnostic report - ready to review, share, or act on."
        )
        st.markdown(homescreen_content)

if __name__ == "__main__":
    main()
