resource "null_resource" "install_dependencies" {
  # This triggers a local pip install to create the layer zip
  provisioner "local-exec" {
    command = <<EOT
      mkdir -p ${path.module}/python
      pip install -r ${var.requirements_path} -t ${path.module}/python
      cd ${path.module} && zip -r dependencies.zip python
      rm -rf ${path.module}/python
    EOT
  }
  triggers = {
    requirements = filemd5(var.requirements_path)
  }
}

resource "aws_lambda_layer_version" "backend_deps" {
  filename   = "${path.module}/dependencies.zip"
  layer_name = "${var.project_name}-backend-deps"
  
  compatible_runtimes = ["python3.11"]
  
  depends_on = [null_resource.install_dependencies]
}

output "layer_arn" {
  value = aws_lambda_layer_version.backend_deps.arn
}