# ARCH-OFFICE-OS SketchUp Ruby Automation Helper
# Run via SketchUp Ruby Console: load 'path/to/sketchup_standard_setup.rb'
model = Sketchup.active_model
model.start_operation('ARCH-OFFICE-OS Setup', true)
opts = model.options['UnitsOptions']
opts['LengthUnit'] = Length::Meter
opts['LengthPrecision'] = 2
%w[A-WALL A-DOOR A-WIND A-FURN A-CEIL A-FLR A-LIGHT].each do |tag|
  model.layers.add(tag)
end
model.commit_operation
puts '[ARCH-OFFICE-OS] SketchUp set to Meters + Standard Tags created.'