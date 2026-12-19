// PresentationML visibility applies to drawing trees, not to the inherited
// background fill, placeholder geometry, theme or slide navigation.
use super::{attr, child, N};

pub(super) fn show_parent_shapes(root: N) -> bool {
    !matches!(attr(root, "showMasterSp").trim(), "0" | "false")
}

pub(super) fn visible(node: N, inherited: bool) -> bool {
    // Only look at this object's non-visual properties. A hidden child or a
    // placeholder inside a group must not suppress its visible siblings.
    for props in node.children().filter(|p| p.is_element()) {
        if child(props, "cNvPr").is_some_and(|v| matches!(attr(v, "hidden").trim(), "1" | "true"))
            || (inherited && child(props, "nvPr").and_then(|p| child(p, "ph")).is_some())
        {
            return false;
        }
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::package::parse;

    #[test]
    fn visibility_is_scoped_to_the_owning_shape() {
        let doc = parse(
            "<grpSp><nvGrpSpPr><cNvPr/></nvGrpSpPr>
             <grpSp><nvGrpSpPr><cNvPr hidden='1'/></nvGrpSpPr></grpSp>
             <sp><nvSpPr><cNvPr/><nvPr><ph/></nvPr></nvSpPr></sp></grpSp>",
        )
        .unwrap();
        let root = doc.root_element();
        assert!(visible(root, true));
        assert!(!visible(child(root, "grpSp").unwrap(), false));
        let placeholder = child(root, "sp").unwrap();
        assert!(visible(placeholder, false));
        assert!(!visible(placeholder, true));
    }
}
