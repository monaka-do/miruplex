//! §§18.3.1.32–33. Validate whole-number bounds without executing expressions.
//! Existing values may lie outside the range. They must still be shown unchanged.
use super::*;

pub(super) fn check(root: &Node) -> Checked<()> {
    root.check("x:dataValidations", &["count"])?;
    count(root)?;
    require(!root.children.is_empty())?;
    for rule in &root.children {
        rule.check(
            "x:dataValidation",
            &[
                "type",
                "operator",
                "sqref",
                "allowBlank",
                "showInputMessage",
                "showErrorMessage",
            ],
        )?;
        if rule.attr("type") != Some("whole")
            || rule.attr("operator").unwrap_or("between") != "between"
        {
            return Err(UNSUPPORTED);
        }
        for attr in ["allowBlank", "showInputMessage", "showErrorMessage"] {
            flag(rule, attr, false)?;
        }
        let ranges = rule.get("sqref")?;
        require(!ranges.trim().is_empty())?;
        for range in ranges.split_ascii_whitespace() {
            area(range)?;
        }
        sequence(rule, &["x:formula1", "x:formula2"])?;
        let bound = |key| {
            text(rule.one(key)?, &[])?
                .trim()
                .parse::<i32>()
                .map_err(|_| UNSUPPORTED)
        };
        if bound("x:formula1")? > bound("x:formula2")? {
            return Err(UNSUPPORTED);
        }
    }
    Ok(())
}
