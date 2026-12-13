"""Business rules ("domain services").

Plain functions that work on models: no HTTP, no JSON and no commits. Keeping rules here
means a view, a script or a test all get the same answer for "what does this invoice total?".
"""
